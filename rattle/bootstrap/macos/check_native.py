#!/usr/bin/env python3
# Modified in 2026 by andrewgoodchild: see CHANGES.md.
"""Run ARM64 engine regressions through the installed Rattle driver, without a network."""
from pathlib import Path
import argparse
import select
import signal
import subprocess as sp
import tempfile

TESTS = Path(__file__).resolve().parent / 'tests'


def private_io_test(source):
    # Use a private file. The bundled test writes to a fixed name under /tmp.
    data = source.read_text().replace('struct Big {', '#[derive(Drop)]\nstruct Big {')
    marker = 'let path: [u8; 27] = ['
    start = data.index(marker) + len(marker)
    end = data.index('];', start)
    name = b'rattle_codegen_scratch.tmp\0'
    assert len(name) == 27
    return data[:start] + ', '.join(map(str, name)) + data[end:]


def check(compiler, folder, suite, args, expected, stdout):
    lib = TESTS / ('features' if suite == 'registers' else suite)
    main = lib / 'app/src/main.rt'
    if suite == 'features':
        code = private_io_test(main)
        main = folder / 'main.rt'
        main.write_text(code)
    if suite == 'registers':
        main = TESTS / 'registers/main.rt'
    core = lib / 'core/src/lib.rt'
    if suite != 'smoke':
        # These minimal fixtures originally targeted the older stage-0 frontend.
        text = core.read_text().replace(
            'spawn_thread(entry: fn(*mut u8), arg: *mut u8, stack: usize)',
            'spawn_thread<T>(entry: unsafe fn(*mut T), arg: *mut T, stack: u64)')
        core = folder / 'core.rt'
        core.write_text('#[lang = "prelude"] pub mod prelude { pub use crate::Drop; }\n' + text)
    binary = folder / suite
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', 'core,std',
            f'core={core}', f'std={lib}/std/src/lib.rt,core',
            f'app={main},core,std'], cwd=folder, check=True, timeout=90)
    sp.run(['codesign', '--verify', binary], cwd=folder, check=True)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if (run.returncode, run.stdout) != (expected, stdout):
        raise SystemExit(f'{suite} {args}: exit={run.returncode}, {run.stdout!r}, {run.stderr!r}')
    print(f'{suite} {args[0]} OK', flush=True)


def check_remainder(compiler, folder, args):
    """The remainder of floats, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'remainder'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/remainder/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 55:
        raise SystemExit(f'remainder {args}: exit={run.returncode}, {run.stderr!r}')
    print(f'remainder {args[0]} OK', flush=True)


def check_extremes(compiler, folder, args):
    """The operators `min` and `max` of floats, which only a library crate can name."""
    core = TESTS.parents[2] / 'library/core/src/lib.rt'
    tests = TESTS / 'extremes'
    binary = folder / 'extremes'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', 'core,std',
            f'core={core}', f'std={tests}/std/src/lib.rt,core',
            f'app={tests}/app/src/main.rt,core,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 55:
        raise SystemExit(f'extremes {args}: check {run.returncode} failed, {run.stderr!r}')
    print(f'extremes {args[0]} OK', flush=True)


def check_sockets(compiler, folder, args):
    """Socket addresses, which have Linux's bytes in a program, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'sockets'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/sockets/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 42:
        raise SystemExit(f'sockets {args}: check {run.returncode} failed, {run.stderr!r}')
    print(f'sockets {args[0]} OK', flush=True)


def check_thread_stack(compiler, folder, args):
    """Stack sizes that a thread asks for, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'thread_stack'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/thread_stack/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 42:
        raise SystemExit(f'thread_stack {args}: check {run.returncode} failed, {run.stderr!r}')
    print(f'thread_stack {args[0]} OK', flush=True)


def check_epoll(compiler, folder, args):
    """epoll (kqueue), fcntl_getfl/fcntl_setfl, and ioctl_fionbio with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'epoll'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/epoll/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 42:
        raise SystemExit(f'epoll {args}: check {run.returncode} failed, {run.stderr!r}')
    print(f'epoll {args[0]} OK', flush=True)


def check_casts(compiler, folder, args):
    """Casts to and from 128 bits, in both dialects, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    for source in ('main.rt', 'rust.rs'):
        binary = folder / 'casts'
        sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
                '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
                *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
                f'app={TESTS}/casts/src/{source},core,os,std'], cwd=folder, check=True, timeout=90)
        run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
        if run.returncode != 55:
            raise SystemExit(f'casts {source} {args}: section {run.returncode - 1} differs from rustc, {run.stderr!r}')
        print(f'casts {source} {args[0]} OK', flush=True)


def check_trait_objects(compiler, folder, args):
    """Upcasts, `Box<Self>` and generic methods of trait objects, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'trait_objects'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/trait_objects/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 42:
        raise SystemExit(f'trait_objects {args}: check {run.returncode} failed, {run.stderr!r}')
    print(f'trait_objects {args[0]} OK', flush=True)


def check_target_cfg(compiler, folder, args):
    """`cfg` in a `.rs` file, which follows the target, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'target_cfg'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/target_cfg/src/main.rs,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 111:
        raise SystemExit(f'target_cfg {args}: exit={run.returncode}, not 111 (apple, aarch64, macos), {run.stderr!r}')
    print(f'target_cfg {args[0]} OK', flush=True)


def check_cold_paths(compiler, folder, args):
    """A failure that two ways lead to, with the real library."""
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    binary = folder / 'cold_paths'
    sp.run([compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={TESTS}/cold_paths/src/main.rt,core,os,std'], cwd=folder, check=True, timeout=90)
    run = sp.run([binary], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 77:
        raise SystemExit(f'cold_paths {args}: exit={run.returncode}, not 77, {run.stderr!r}')
    print(f'cold_paths {args[0]} OK', flush=True)


C_POINTERS = TESTS / 'c_pointers'
# Each program in tests/c_pointers/src: whether it calls abi.c, its exit status and what it prints.
C_POINTER_PROGRAMS = {
    'main': (True, 42, b''),
    'own': (False, 0, b'42\n'),
    'qsort': (False, 0, b'1 2 3 4\n'),
    'dlsym': (False, 0, b'7\n'),
    'imports': (False, 0, b'4 4 4 4\n97 98 99\n'),
    'panic': (False, -signal.SIGTRAP, b''),
}


def c_pointer_command(compiler, binary, args, dylib, source):
    lib = TESTS.parents[2] / 'library'
    crates = {'core': '', 'os': ',core', 'global': ',core', 'access': ',core,os',
              'alloc': ',core,global', 'heap': ',core,os,access,alloc',
              'std': ',core,os,access,heap,global,alloc'}
    return [compiler, 'build', '--unproved', '--target', 'arm64-macos', *args,
            *(['--image', dylib] if dylib else []),
            '--crate-name', 'app', '--output', binary, '--library-crates', ','.join(crates),
            *(f'{name}={lib}/{name}/src/lib.rt{uses}' for name, uses in crates.items()),
            f'app={source},core,os,std']


def build_c_half(folder):
    dylib = folder / 'libabi.dylib'
    sp.run(['clang', '-O2', '-Wall', '-Wextra', '-Werror', '-dynamiclib', '-o', dylib,
            C_POINTERS / 'abi.c'], check=True, timeout=90)
    return dylib


def check_c_pointers(compiler, folder, args):
    """`extern "C" fn` pointers between our code and a C compiler's, with the real library."""
    dylib, binary = build_c_half(folder), folder / 'c_pointers'
    for name, (uses_c, status, stdout) in C_POINTER_PROGRAMS.items():
        sp.run(c_pointer_command(compiler, binary, args, dylib if uses_c else None, C_POINTERS / f'src/{name}.rt'),
               cwd=folder, check=True, timeout=180)
        run = sp.run([binary], cwd=folder, capture_output=True, timeout=60)
        if (run.returncode, run.stdout) != (status, stdout):
            raise SystemExit(f'c_pointers {name} {args}: exit={run.returncode}, {run.stdout!r}, {run.stderr!r}')
    print(f'c_pointers {args[0]} OK', flush=True)


def check_c_pointers_again(compiler, folder):
    """The same in a session that links again after each edit. Some change only what a pointer points to."""
    source, binary = folder / 'edited.rt', folder / 'edited'
    texts = {name: (C_POINTERS / f'src/{name}.rt').read_text() for name in C_POINTER_PROGRAMS}
    expected = {name: (status, stdout) for name, (_, status, stdout) in C_POINTER_PROGRAMS.items()}
    down = texts['qsort'].replace('*a - *b', '*b - *a')
    plain = 'use std::println;\n\nfn main() { println!("plain"); }\n'
    rounds = [(plain, (0, b'plain\n')), (texts['qsort'], expected['qsort']), (down, (0, b'4 3 2 1\n')),
              (texts['imports'], expected['imports']), (texts['own'], expected['own']), (plain, (0, b'plain\n')),
              (texts['dlsym'], expected['dlsym']), (texts['imports'], expected['imports'])]
    source.write_text(rounds[0][0])
    with sp.Popen(c_pointer_command(compiler, binary, ['--incremental'], None, source),
                  stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL) as session:
        try:
            for index, (text, wanted) in enumerate(rounds):
                if index > 0:
                    source.write_text(text)
                    session.stdin.write(b'\n')
                    session.stdin.flush()
                if not select.select([session.stdout], [], [], 180)[0]:
                    raise SystemExit(f'c_pointers --incremental: round {index} takes too long')
                status = session.stdout.readline()
                if status != b'ok\n':
                    raise SystemExit(f'c_pointers --incremental: round {index} gave {status!r}')
                run = sp.run([binary], capture_output=True, timeout=60)
                if (run.returncode, run.stdout) != wanted:
                    raise SystemExit(f'c_pointers --incremental: round {index}: exit={run.returncode}, '
                                     f'{run.stdout!r}, {run.stderr!r}')
        finally:
            session.stdin.close()
            if session.poll() is None:
                session.terminate()
    print('c_pointers --incremental OK', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    compiler = parser.parse_args().compiler.resolve()
    with tempfile.TemporaryDirectory() as temp:
        for args in (['--baseline'], ['-O3', '--whole-program', '--no-fallback']):
            check(compiler, Path(temp), 'smoke', args, 55, b'Hello from native Rattle ARM64 on macOS!\n')
            check(compiler, Path(temp), 'features', args, 0, b'ALL 7 SUITES PASSED OK!\n')
            check(compiler, Path(temp), 'registers', args, 0, b'')
            check_remainder(compiler, Path(temp), args)
            check_extremes(compiler, Path(temp), args)
            check_sockets(compiler, Path(temp), args)
            check_thread_stack(compiler, Path(temp), args)
            check_epoll(compiler, Path(temp), args)
            check_casts(compiler, Path(temp), args)
            check_trait_objects(compiler, Path(temp), args)
            check_target_cfg(compiler, Path(temp), args)
            check_cold_paths(compiler, Path(temp), args)
            check_c_pointers(compiler, Path(temp), args)
        check_c_pointers_again(compiler, Path(temp))


if __name__ == '__main__':
    main()
