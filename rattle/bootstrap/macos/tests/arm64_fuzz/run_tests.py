#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Builds random programs for arm64-macos at both levels, and compares what they do with an interpreter in Python.

The programs are loops that change a few locals and may leave through a call that never returns. These are what the last
passes over the code (`buf/settle`, `route` and `tidy`) work on. The same seed always gives the same program.

    python3 -B run_tests.py build/rattle                     # a few seeds, in some seconds
    python3 -B run_tests.py build/rattle --seed 100 --seeds 20
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import random
import subprocess as sp
import sys
import tempfile

LIBRARY = Path(__file__).resolve().parents[4] / 'library'
CRATES = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os', 'alloc': ',core,global',
          'heap': ',core,os,access,alloc', 'std': ',core,os,access,heap,global,alloc'}
LEVELS = {'baseline': ['--baseline'], 'O3': ['-O3', '--whole-program', '--no-fallback']}
MASK = (1 << 64) - 1
LOCALS = ['a', 'b', 'c', 'd']
NUMBERS = [0, 1, 2, 3, 5, 7, 8, 15, 64, 255, 4095, 4096]
ROUNDS = 40
INPUTS = 6

# What each operator is in Rattle, and what it gives.
BINARY = {
    'and': ('({} & {})', lambda x, y: x & y),
    'or': ('({} | {})', lambda x, y: x | y),
    'xor': ('({} ^ {})', lambda x, y: x ^ y),
    'add': ('{}.wrapping_add({})', lambda x, y: (x + y) & MASK),
    'mul': ('{}.wrapping_mul({})', lambda x, y: (x * y) & MASK),
}
UNARY = {
    'not': ('(!{})', lambda x: x ^ MASK),
    'step': ('step({})', lambda x: (x * 3 + 1) & MASK),
    **{f'shl{k}': (f'({{}} << {k})', lambda x, k=k: (x << k) & MASK) for k in range(9)},
}
COMPARE = {'<': lambda x, y: x < y, '<=': lambda x, y: x <= y, '>': lambda x, y: x > y,
           '>=': lambda x, y: x >= y, '==': lambda x, y: x == y, '!=': lambda x, y: x != y}


class Die(Exception):
    """The call that never returns, with its argument."""


class Continue(Exception):
    pass


class Break(Exception):
    pass


class Maker:
    """Makes functions. An expression is a name, a number or a tuple that starts with an operator."""

    def __init__(self, seed):
        self.random = random.Random(seed)

    def atom(self):
        return self.random.choice(LOCALS if self.random.random() < .7 else NUMBERS)

    def expression(self):
        kind = self.random.random()
        if kind < .65:
            operator = self.random.choices(list(BINARY), [5, 5, 5, 3, 1])[0]
            return (operator, self.atom(), self.atom())
        if kind < .9:
            return (self.random.choice(list(UNARY)), self.atom())
        return self.atom()

    def condition(self):
        left = self.random.choice(LOCALS + ['i', 'i', 'n'])
        return (self.random.choice(list(COMPARE)), left, self.random.choice(['n', 'i', self.atom()]))

    def statement(self, depth):
        kind = self.random.random()
        if kind < .55:
            return ('set', self.random.choice(LOCALS), self.expression())
        if kind < .8:
            return ('die', self.condition(), self.random.choice([self.atom(), self.expression()]))
        if kind < .9 and depth:
            return ('if', self.condition(), self.body(1, 2, depth - 1), self.body(0, 2, depth - 1))
        return ('continue' if kind < .95 else 'break', self.condition())

    def body(self, least, most, depth):
        return [self.statement(depth) for _ in range(self.random.randint(least, most))]

    def sets(self):
        return [('set', self.random.choice(LOCALS), self.expression()) for _ in range(self.random.randint(1, 5))]

    def function(self):
        shape = self.random.choice(['while', 'straight', 'ways'])
        if shape == 'while':
            return (shape, self.body(1, 6, 1))
        # These only end in `die`, whose test is the first in the loop. In `ways`, two ways lead back to it.
        dies = self.random.choice(LOCALS)
        return (shape, dies, self.sets()) if shape == 'straight' else (shape, dies, self.sets(), self.sets())


def text(it):
    if isinstance(it, int):
        return f'{it}u64'
    if isinstance(it, str):
        return it
    if it[0] in COMPARE:
        return f'{text(it[1])} {it[0]} {text(it[2])}'
    form = (BINARY.get(it[0]) or UNARY[it[0]])[0]
    return form.format(*map(text, it[1:]))


def lines(body, indent):
    pad = '    ' * indent
    for it in body:
        if it[0] == 'set':
            yield f'{pad}{it[1]} = {text(it[2])};'
        elif it[0] == 'die':
            yield f'{pad}if {text(it[1])} {{ die({text(it[2])}); }}'
        elif it[0] == 'if':
            yield f'{pad}if {text(it[1])} {{'
            yield from lines(it[2], indent + 1)
            yield f'{pad}}} else {{'
            yield from lines(it[3], indent + 1)
            yield f'{pad}}}'
        else:
            yield f'{pad}if {text(it[1])} {{ {it[0]}; }}'


def source_of(name, function):
    yield '#[inline(never)]'
    yield f'fn {name}(a0: u64, b0: u64, c0: u64, d0: u64, n: u64) -> u64 {{'
    yield from (f'    let mut {it} = {it}0;' for it in LOCALS)
    if function[0] == 'while':
        yield '    let mut next = 0u64;'
        yield f'    while next < {ROUNDS} {{'
        yield '        let i = next;'
        yield '        next = next.wrapping_add(1);'
        yield from lines(function[1], 2)
        yield '    }'
        yield '    a ^ b ^ c ^ d'
    else:
        yield '    let mut i = 0u64;'
        yield '    loop {'
        yield f'        if i >= n {{ die({function[1]}); }}'
        if function[0] == 'ways':
            yield '        i = i.wrapping_add(1);'
            yield '        if i & 1 == 0 {'
            yield from lines(function[2], 3)
            yield '            continue;'
            yield '        }'
            yield from lines(function[3], 2)
            yield '        continue;'
        else:
            yield from lines(function[2], 2)
            yield '        i = i.wrapping_add(1);'
        yield '    }'
    yield '}'


def program(functions):
    out = ['#![dialect(Rust)]', 'use std::process::ExitCode;', '',
           '#[inline(never)]', 'fn die(y: u64) -> ! { std::process::exit((y & 255) as i32) }', '',
           '#[inline(never)]', 'fn step(x: u64) -> u64 { x.wrapping_mul(3).wrapping_add(1) }', '',
           'fn number(text: Option<String>) -> u64 {', '    let mut out = 0u64;', '    if let Some(text) = text {',
           "        for c in text.as_bytes().iter() { out = out.wrapping_mul(10).wrapping_add((*c - 48) as u64); }",
           '    }', '    out', '}', '']
    for i, function in enumerate(functions):
        out += [*source_of(f'f{i}', function), '']
    out += ['fn main() -> ExitCode {', '    let mut args = std::env::args();', '    let _ = args.next();',
            '    let which = number(args.next());']
    out += [f'    let {it} = number(args.next());' for it in LOCALS + ['n']]
    out += ['    let out = match which {', *(f'        {i} => f{i}(a, b, c, d, n),' for i in range(len(functions))),
            '        _ => 0,', '    };', '    ExitCode::from((out & 255) as u8)', '}', '']
    return '\n'.join(out)


def value(it, now):
    if isinstance(it, int):
        return it
    if isinstance(it, str):
        return now[it]
    act = COMPARE.get(it[0]) or (BINARY.get(it[0]) or UNARY[it[0]])[1]
    return act(*(value(x, now) for x in it[1:]))


def run(body, now):
    for it in body:
        if it[0] == 'set':
            now[it[1]] = value(it[2], now)
        elif it[0] == 'if':
            run(it[2] if value(it[1], now) else it[3], now)
        elif value(it[1], now):
            if it[0] == 'die':
                raise Die(value(it[2], now))
            raise Continue if it[0] == 'continue' else Break


def expected(function, inputs):
    """The exit code that the function should lead to."""
    now = dict(zip(LOCALS + ['n'], inputs), i=0)
    try:
        if function[0] != 'while':
            while now['i'] < now['n']:
                now['i'] += 1
                if function[0] == 'ways':
                    run(function[2] if now['i'] & 1 == 0 else function[3], now)
                else:
                    now['i'] -= 1
                    run(function[2], now)
                    now['i'] += 1
            raise Die(now[function[1]])
        for i in range(ROUNDS):
            now['i'] = i
            try:
                run(function[1], now)
            except Continue:
                pass
    except Break:
        pass
    except Die as it:
        return it.args[0] & 255
    return (now['a'] ^ now['b'] ^ now['c'] ^ now['d']) & 255


def build(compiler, source, binary, flags):
    done = sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *flags, '--crate-name', 'app',
                   '--output', binary, '--library-crates', ','.join(CRATES),
                   *(f'{name}={LIBRARY}/{name}/src/lib.rt{uses}' for name, uses in CRATES.items()),
                   f'app={source},core,os,std'], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise SystemExit(f'{source} does not build with {flags}:\n{done.stderr[-3000:]}')


def check(compiler, folder, seed, count, pool):
    """Gives the number of functions that go wrong, each at one level."""
    maker = Maker(seed)
    functions = [maker.function() for _ in range(count)]
    source = folder / f'seed{seed}.rt'
    source.write_text(program(functions))
    binaries = {level: folder / f'seed{seed}-{level}' for level in LEVELS}
    list(pool.map(lambda level: build(compiler, source, binaries[level], LEVELS[level]), LEVELS))

    cases = [(i, [maker.random.choice([0, 1, 2, 3, 77, 200, 5000]) for _ in LOCALS] + [maker.random.choice([0, 0, 1, 2, 5, 39])])
             for i in range(count) for _ in range(INPUTS)]

    def codes(case):
        i, inputs = case
        return {level: sp.run([binary, str(i), *map(str, inputs)], capture_output=True, timeout=30).returncode
                for level, binary in binaries.items()}

    wrong = {}
    for (i, inputs), found in zip(cases, pool.map(codes, cases)):
        want = expected(functions[i], inputs)
        for level, code in found.items():
            if code != want:
                wrong.setdefault((i, level), (inputs, want, code))
    for (i, level), (inputs, want, code) in list(wrong.items())[:3]:
        print(f'seed {seed}, {level}: f{i}{tuple(inputs)} gives {code}, not {want}')
        print('\n'.join(source_of(f'f{i}', functions[i])))
    print(f'seed {seed}: {len(cases) * len(LEVELS)} runs, {len(wrong)} wrong', flush=True)
    return len(wrong)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--seed', type=int, default=1, help='the first seed')
    parser.add_argument('--seeds', type=int, default=4, help='how many seeds')
    parser.add_argument('--functions', type=int, default=100, help='how many functions a program has')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor(8) as pool:
        wrong = [check(args.compiler.resolve(), Path(temp), seed, args.functions, pool)
                 for seed in range(args.seed, args.seed + args.seeds)]
    if any(wrong):
        sys.exit('Some programs go wrong.')


if __name__ == '__main__':
    main()
