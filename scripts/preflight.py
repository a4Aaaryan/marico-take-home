"""Read-only local readiness checks; no downloads, inference or microphone access."""
import argparse
import importlib.metadata
import json
import re
from urllib.parse import urlsplit

from app.settings import load_settings
from scripts.release_support import SOURCES,digest,validated_gate


def inspect(settings,root,*,server=False):
    def installed(name):
        try: return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: return None
    base=[]
    for line in (root/'requirements.lock.txt').read_text(encoding='utf-8').splitlines():
        match=re.fullmatch(r'([A-Za-z0-9_-]+)==([^ ;]+)',line)
        if match:
            actual=installed(match[1]); base.append({'package':match[1],'expected':match[2],'installed':actual,'matches':actual==match[2]})
    packages={name:installed(name) for name in ['faster-whisper','ctranslate2','kokoro','torch','transformers','av','soundfile','espeakng-loader','psutil']}
    manifest_path=root/'results/stage4_model_manifest.json'
    models=[]
    if manifest_path.exists():
        for entry in json.loads(manifest_path.read_text(encoding='utf-8'))['files']:
            path=root/entry['path'].replace('\\','/')
            if not path.resolve().is_relative_to((root/'models').resolve()): raise ValueError('Unsafe model manifest path')
            models.append({'path':path.relative_to(root).as_posix(),'present_with_expected_size':path.is_file() and path.stat().st_size==entry['bytes']})
    executable=list((root/'models/llama').rglob('llama-server.exe'))
    try:
        gate=validated_gate(root); regression={'passed':True,'tests':gate['test_counts']['tests']}
    except (ValueError,OSError,json.JSONDecodeError): regression={'passed':False,'reason':'Missing, failed or stale Stage 9 verification'}
    url=urlsplit(settings.llm_url)
    local=url.scheme=='http' and url.hostname in {'127.0.0.1','localhost','::1'} and not url.username and not url.password
    health={'checked':False,'ready':False}
    if server and local:
        import httpx
        try:
            response=httpx.get(f'{url.scheme}://{url.netloc}/health',timeout=3,trust_env=False)
            health={'checked':True,'ready':response.status_code==200}
        except httpx.TransportError: health={'checked':True,'ready':False}
    ready=bool(base) and all(x['matches'] for x in base) and all(packages.values()) and bool(models) and all(x['present_with_expected_size'] for x in models) and len(executable)==1 and local and regression['passed']
    if server: ready=ready and health['ready']
    return {'stage':9,'operational_preflight_passed':ready,'regression':regression,'base_dependencies':base,
            'optional_voice_packages':packages,'model_files':models,'model_check':'presence/size only; model download SHA256 provenance is recorded separately',
            'llama_executable_found':len(executable)==1,'llm_endpoint_is_loopback':local,'server_health':health,
            'source_sha256':{name:digest(root/name) for name in SOURCES},
            'voice_validated':False,'verified_languages':settings.verified_languages,
            'release_status':'awaiting user microphone/pronunciation acceptance; Hindi and latency gaps remain',
            'checks_do_not_prove':'GPU inference, pronunciation, model quality or production readiness',
            'microphone_opened':False,'model_inference_run':False,'paid_api_requests':0,'downloads':0}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server',action='store_true',help='Also check the configured loopback LLM health endpoint')
    args=parser.parse_args()
    settings,root=load_settings()
    report=inspect(settings,root,server=args.server)
    (root/'results/stage9_preflight.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not report['operational_preflight_passed']: raise SystemExit(1)


if __name__=='__main__': main()
