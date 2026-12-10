"""Allowlisted source packaging and evidence provenance; no runtime databases."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import zipfile


SOURCES=('Marico_Synthetic_Data.xlsx','Marico_Candidate_Challenge (002).docx',
         'IMPLEMENTATION_PLAN_V5.md','MARICO_EVALUATOR_BRIEF_V2.md')
TOP=(*SOURCES,'README.md','EVALUATOR_BRIEF.md','DEMO_RUNBOOK.md','config.json',
     'requirements.txt','requirements.lock.txt','requirements-voice.txt',
     'requirements-voice.lock.txt','requirements-browser.txt','.gitignore','.gitattributes','.env.example',
     'IMPLEMENTATION_PLAN_V6.md','UI_OVERHAUL.md','FULL_DUPLEX.md','LATENCY_OPTIMIZATION.md')
DIRECTORIES={'app':{'.py','.html','.js','.css','.svg','.wasm'},'scripts':{'.py'},'tests':{'.py'},'docs':{'.md'}}
ASSETS=('app/static/vendor/libfvad/dist/libfvad.wasm','app/static/vendor/libfvad/LICENSE',
        'app/static/vendor/libfvad/AUTHORS','app/static/vendor/libfvad/PATENTS','app/static/vendor/libfvad/README.md',
        'tests/fixtures/speech-gate-yes.wav','tests/fixtures/speech-gate-yes.md',
        'tests/data/relationship_development.jsonl','tests/data/relationship_heldout.jsonl',
        'tests/data/recommendation_review_5.json','tests/data/live_call_regressions.json')
CURRENT_EVIDENCE={'industrial_ui.json','duplex_browser.json','speech_gate.json','voice_mode.json',
                  'call_end_live.json','final_audit.json','ui_desk.png','ui_receipt.png','duplex_desk.png'}


def digest(path):
    with path.open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


def checked(root,path):
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Package paths must be regular files inside the project')
    if any(parent.is_symlink() for parent in path.parents if parent!=root.parent):
        raise ValueError('Package directories must not be symbolic links')
    if not path.is_file() or path.stat().st_size>10*1024*1024:
        raise ValueError('Package file is missing or exceeds the 10 MiB source/evidence limit: '+path.name)
    return path


def code_files(root):
    root=Path(root)
    paths=[]
    for folder,suffixes in DIRECTORIES.items():
        for path in (root/folder).rglob('*'):
            relative=path.relative_to(root/folder)
            if any(part.startswith('.') or part=='__pycache__' for part in relative.parts): continue
            if path.suffix in suffixes: paths.append(checked(root,path))
    paths.extend(checked(root,root/name) for name in ASSETS)
    return sorted(set(paths))


def implementation_fingerprint(root):
    root=Path(root)
    files=code_files(root)+[root/name for name in (*SOURCES,'config.json','requirements.txt',
           'requirements.lock.txt','requirements-voice.txt','requirements-voice.lock.txt','requirements-browser.txt',
           '.github/workflows/tests.yml')]
    records={p.relative_to(root).as_posix():digest(checked(root,p)) for p in sorted(files)}
    return hashlib.sha256(json.dumps(records,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def payload(root):
    root=Path(root)
    paths=code_files(root)+[checked(root,root/name) for name in TOP]
    paths.append(checked(root,root/'.github/workflows/tests.yml'))
    for path in (root/'results').iterdir():
        if path.name=='stage9_package.json': continue  # Never hash a package's own report into itself.
        if (path.name.startswith('stage') or path.name in CURRENT_EVIDENCE | {'workbook_profile.json','environment_stage1.json'}) and path.suffix in {'.json','.xml','.png'}:
            paths.append(checked(root,path))
    for path in (root/'results/industrial').glob('*.png'): paths.append(checked(root,path))
    return sorted(set(paths))


def validated_gate(root):
    gate=json.loads((root/'results/stage9_verification.json').read_text(encoding='utf-8'))
    if not gate.get('passed') or gate.get('implementation_sha256')!=implementation_fingerprint(root):
        raise ValueError('Stage 9 verification is failed or stale; run scripts.verify_stage9 first')
    return gate


def build_bundle(root,destination):
    root=Path(root).resolve(); destination=Path(destination).resolve()
    if not destination.is_relative_to(root/'runtime') or destination.suffix!='.zip':
        raise ValueError('Write the source bundle to a .zip inside runtime/')
    gate=validated_gate(root)
    files=payload(root)
    blobs={p.relative_to(root).as_posix():p.read_bytes() for p in files}
    records={name:{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for name,data in blobs.items()}
    manifest={'format':1,'implementation_sha256':gate['implementation_sha256'],'files':records,
              'contents':'source, supplied synthetic inputs, licensed browser VAD and test fixtures, documentation and evidence; cloud demo needs no local LLM weights',
              'acceptance_status':'presentation prototype; complete human multilingual and real-room acoustic acceptance remain manual',
              'excluded':['local LLM weights','runtime databases','recorded call audio','logs','credentials','caches','.git','.venv']}
    blobs['MANIFEST.json']=(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode()
    destination.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent,suffix='.zip',delete=False) as temp:
        temporary=Path(temp.name)
    try:
        with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for name,data in sorted(blobs.items()):
                info=zipfile.ZipInfo(name,date_time=(2026,11,20,17,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED; info.external_attr=0o100644<<16
                archive.writestr(info,data)
        with zipfile.ZipFile(temporary) as archive:
            if archive.testzip() is not None: raise ValueError('Archive failed integrity verification')
            for name,record in records.items():
                if hashlib.sha256(archive.read(name)).hexdigest()!=record['sha256']: raise ValueError('Archive content differs from manifest')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {'stage':9,'passed':True,'path':destination.relative_to(root).as_posix(),
            'bytes':destination.stat().st_size,'sha256':digest(destination),'files':len(blobs),
            'implementation_sha256':gate['implementation_sha256'],'acceptance_status':manifest['acceptance_status'],
            'models_included':False,'configured_runtime_database_used':False,'paid_api_requests':0}
