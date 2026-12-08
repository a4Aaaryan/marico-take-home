"""Explicit, resumable local-model setup. Never called by the application."""
import concurrent.futures
import argparse
import hashlib
import json
import http.client
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'models'
REPOS = {
    'llm': ('unsloth/Qwen3-4B-Instruct-2507-GGUF', 'a06e946bb6b655725eafa393f4a9745d460374c9', ['Qwen3-4B-Instruct-2507-Q4_K_M.gguf']),
    'stt': ('Systran/faster-whisper-small', '536b0662742c02347bc0e980a01041f333bce120', ['config.json', 'model.bin', 'tokenizer.json', 'vocabulary.txt', 'preprocessor_config.json']),
    'tts': ('hexgrad/Kokoro-82M', 'f3ff3571791e39611d31c381e3a41a3af07b4987', ['config.json', 'kokoro-v1_0.pth', 'voices/af_heart.pt', 'voices/hf_alpha.pt']),
}
BINARIES = [
    ('llama-b13045-bin-win-cuda-12.4-x64.zip', '4bb811559913f73c3168fd011d33eaee2ce6ffae953c373c8f39b6908cf651f2'),
    ('cudart-llama-bin-win-cuda-12.4-x64.zip', '8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6'),
]


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(url, path, expected=None, size=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (size is None or path.stat().st_size == size):
        if expected is None or sha256(path) == expected:
            return {'path': str(path.relative_to(ROOT)), 'url': url, 'sha256': sha256(path), 'bytes': path.stat().st_size}
    part = path.with_suffix(path.suffix + '.part')
    for attempt in range(64):
        offset = part.stat().st_size if part.exists() else 0
        if size and offset == size:
            break
        end = min(offset + 64 * 1024 * 1024, size) - 1 if size else None
        headers = {'Range': f'bytes={offset}-{end}'} if size else {}
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                content_range = response.headers.get('Content-Range', '')
                if response.status == 206 and not content_range.startswith(f'bytes {offset}-'):
                    raise ValueError(f'Server returned the wrong download range: {content_range}')
                append = offset and response.status == 206
                with part.open('ab' if append else 'wb') as stream:
                    while block := response.read(1024 * 1024):
                        stream.write(block)
        except (TimeoutError, urllib.error.URLError, http.client.IncompleteRead) as exc:
            print(f'Retrying interrupted download {path.name}: {type(exc).__name__}', flush=True)
            continue
        if not size or part.stat().st_size == size:
            break
        if part.stat().st_size <= offset:
            raise ValueError(f'Download made no progress: {path.name}')
        print(f'Resuming {path.name}: {part.stat().st_size}/{size}', flush=True)
    digest = sha256(part)
    if expected and digest != expected:
        raise ValueError(f'Checksum mismatch: {path.name}; remove its .part before retrying')
    if size and part.stat().st_size != size:
        raise ValueError(f'Incomplete download: {path.name}')
    part.replace(path)
    print(f'Ready: {path.relative_to(ROOT)}', flush=True)
    return {'path': str(path.relative_to(ROOT)), 'url': url, 'sha256': digest, 'bytes': path.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extra-hindi-voices', action='store_true', help='Only download the three small alternative Kokoro Hindi speaker packs')
    args = parser.parse_args()
    jobs = []
    selected_repos = REPOS
    if args.extra_hindi_voices:
        repo, revision, _ = REPOS['tts']
        selected_repos = {'tts': (repo, revision, ['voices/hf_beta.pt','voices/hm_omega.pt','voices/hm_psi.pt'])}
    for folder, (repo, revision, selected) in selected_repos.items():
        with urllib.request.urlopen(f'https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true', timeout=30) as response:
            metadata = json.load(response)
        files = {entry['rfilename']: entry for entry in metadata['siblings']}
        for name in selected:
            if name not in files:
                if name == 'preprocessor_config.json':
                    continue  # Not present in older CTranslate2 exports.
                raise ValueError(f'Missing required model file: {repo}/{name}')
            entry = files[name]
            jobs.append((f'https://huggingface.co/{repo}/resolve/{revision}/{name}', MODELS / folder / name, entry.get('lfs', {}).get('sha256'), entry['size']))
    for name, digest in [] if args.extra_hindi_voices else BINARIES:
        jobs.append((f'https://github.com/ggml-org/llama.cpp/releases/download/b13045/{name}', MODELS / 'downloads' / name, digest, None))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(lambda args: download(*args), jobs))
    if args.extra_hindi_voices:
        report = {'repositories': selected_repos, 'files': records}
        (ROOT / 'results' / 'stage4_hindi_voice_manifest.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        print('Alternative Hindi voice packs ready.', flush=True)
        return
    destination = MODELS / 'llama'
    destination.mkdir(exist_ok=True)
    for name, _ in BINARIES:
        with zipfile.ZipFile(MODELS / 'downloads' / name) as archive:
            for member in archive.infolist():
                target = (destination / member.filename).resolve()
                if not target.is_relative_to(destination.resolve()):
                    raise ValueError('Unsafe archive path')
            archive.extractall(destination)
    report = {'repositories': REPOS, 'llama_release': 'b13045', 'files': records}
    (ROOT / 'results' / 'stage4_model_manifest.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print('Model setup complete; no API credentials or billing used.', flush=True)


if __name__ == '__main__':
    main()
