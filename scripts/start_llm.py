"""Run the pinned, loopback-only llama.cpp server (Ctrl+C to stop)."""
import argparse
from pathlib import Path
import subprocess


def command(root):
    executables = list((root / 'models' / 'llama').rglob('llama-server.exe'))
    if len(executables) != 1:
        raise SystemExit('Run python -m scripts.download_models first (Windows x64 runtime)')
    return [str(executables[0]), '--model', str(root / 'models' / 'llm' / 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf'),
            '--host', '127.0.0.1', '--port', '8081', '--alias', 'qwen3-4b',
            '--ctx-size', '4096', '--parallel', '1', '--n-gpu-layers', '99',
            '--batch-size', '256', '--ubatch-size', '128', '--threads', '4', '--flash-attn', 'on']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--background', action='store_true', help='Hidden process; logs and PID in runtime/')
    mode.add_argument('--stop', action='store_true', help='Stop only the recorded server from this workspace')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.stop:
        import psutil
        pid_file = root / 'runtime' / 'llama.pid'
        if not pid_file.exists():
            raise SystemExit('No recorded background server')
        try:
            process = psutil.Process(int(pid_file.read_text()))
            expected = (root / 'models' / 'llama').resolve()
            if process.name().lower() != 'llama-server.exe' or not Path(process.exe()).resolve().is_relative_to(expected):
                raise SystemExit('PID does not belong to this workspace server; refusing to stop it')
            process.terminate()
            process.wait(timeout=10)
        except psutil.NoSuchProcess:
            pass
        pid_file.unlink()
        print('Workspace background server stopped')
        return
    argv = command(root)
    if args.background:
        import socket
        probe = socket.socket()
        try:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(('127.0.0.1', 8081))
        except OSError:
            raise SystemExit('Port 8081 is already occupied; no second server started')
        finally:
            probe.close()
        runtime = root / 'runtime'
        runtime.mkdir(exist_ok=True)
        with (runtime / 'llama.stdout.log').open('ab') as stdout, (runtime / 'llama.stderr.log').open('ab') as stderr:
            process = subprocess.Popen(argv, cwd=root, stdout=stdout, stderr=stderr, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        (runtime / 'llama.pid').write_text(str(process.pid))
        print(f'Local server PID {process.pid}; readiness: http://127.0.0.1:8081/health')
    else:
        try:
            raise SystemExit(subprocess.call(argv, cwd=root))
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
