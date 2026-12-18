"""Package the already-built executable with application source and documentation."""
import argparse
import hashlib
import json
import tempfile
import sys
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dadan import VERSION
from dadan.storage.store import _settings
from dadan.game.preflight import MESSAGES
from tools.build_identity import HERO_FILES, check_executable, resource_files
NAME='大蛋小助手'
DEST=ROOT/'dist'
FILES=['main.py','Dadan.spec','requirements.txt','.gitignore','LICENSE','README.md','PRODUCT.md','DESIGN.md','NOTICE.md','THIRD_PARTY.md']
DIRS=['dadan','ui','tests','tools','docs','licenses']


def source_files():
    for name in [*FILES, *HERO_FILES]:
        p=ROOT/name
        if not p.is_file():
            raise FileNotFoundError(p)
        yield p
    for directory in DIRS:
        for p in sorted((ROOT/directory).rglob('*')):
            if p.is_file() and not any(x=='__pycache__' for x in p.parts) and p.suffix not in ('.pyc','.qmlc'):
                if p.name.lower() in {'private_key.txt','server_secrets.txt','license.json','settings.json',
                                      'trial.json','device-history.dat'} or p.suffix.lower() in ('.pfx','.key','.exe'):
                    raise ValueError(f'请移除源码目录中的非发行文件 {p.name}')
                yield p


def launchers():
    for title,args in [('离线演示','--demo'),('兼容启动','--software'),('兼容演示','--demo --software')]:
        lines=['@echo off','chcp 65001 >nul','setlocal','set "QT_QPA_PLATFORM=windows"',
               f'start "" "%~dp0{NAME}.exe" {args}','endlocal','']
        yield title+'.cmd','\r\n'.join(lines)
    lines=['@echo off','chcp 65001 >nul','setlocal','set "ERRORLEVEL="',
           f'echo {NAME} {VERSION}  连接自检', 'echo 只读验证当前用户客户端的 LCU 阶段，不读取账号资料或执行游戏操作。',
           f'"%~dp0{NAME}.exe" --check-client','set "result=%ERRORLEVEL%"','set "message=自检未能完成，请确认已完整解压。"']
    lines.extend(f'if "%result%"=="{code}" set "message={msg}"' for code,msg in MESSAGES.items())
    lines.extend(['echo %message%','pause','exit /b %result%',''])
    yield '连接自检.cmd','\r\n'.join(lines)


def validate(dist):
    from PyInstaller.archive.readers import CArchiveReader
    exe=dist/(NAME+'.exe')
    if not exe.is_file():
        raise FileNotFoundError(f'请先构建 {exe}')
    check_executable(exe, ROOT)
    archive=CArchiveReader(str(exe))
    entries={Path(key).as_posix():key for key in archive.toc}
    for path in entries:
        if path.lower().startswith('assets/') and path not in HERO_FILES:
            raise ValueError(f'客户端含有未列入发行清单的素材：{path}')
        if (Path(path).name.lower() in {'private_key.txt','server_secrets.txt','trial.json','license.json',
                                       'device-history.dat','settings.json'} or 'issuer/' in path.lower()):
            raise ValueError('客户端包含非发行文件')
    for src in resource_files(ROOT):
        rel=src.relative_to(ROOT).as_posix()
        if rel not in entries or archive.extract(entries[rel])!=src.read_bytes():
            raise ValueError(f'构建资源不一致：{rel}')


def write_archives(dist, release):
    """Keep the matching source distribution alongside the three-file portable ZIP."""
    source=release/'Dadan8-source.zip'
    with zipfile.ZipFile(source,'w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
        for p in source_files():
            z.write(p,Path('Dadan8-source')/p.relative_to(ROOT))
    title=f'{NAME}-{VERSION}-正式版'
    archive=release/f'{title}.zip'
    defaults=json.dumps(_settings({}),ensure_ascii=False,indent=2)+'\n'
    guide=(ROOT/'docs/使用说明.txt').read_text(encoding='utf-8-sig').replace('{VERSION}', VERSION)
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
        z.write(dist/(NAME+'.exe'),f'{title}/{NAME}.exe')
        z.writestr(f'{title}/settings.json',defaults.encode('utf-8'))
        z.writestr(f'{title}/使用说明.txt',guide.replace('\n','\r\n').encode('utf-8-sig'))
    result={}
    for p in (archive, source):
        with p.open('rb') as f:
            result[p.name]=dict(bytes=p.stat().st_size,sha256=hashlib.file_digest(f,'sha256').hexdigest())
    (release/'SHA256.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


def pack(dist=DEST, output=ROOT/'releases'):
    validate(dist)
    release=output/VERSION
    if release.exists():
        raise FileExistsError(f'已保留现有版本 {release}，请指定新的 --output 目录')
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        staging=Path(temp)/VERSION
        staging.mkdir()
        result=write_archives(dist,staging)
        staging.rename(release)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--dist',type=Path,default=DEST,help='包含主程序的构建目录')
    parser.add_argument('--output',type=Path,default=ROOT/'releases')
    args=parser.parse_args()
    pack(args.dist,args.output)
