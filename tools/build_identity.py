"""Shared by the Windows build and the packager. No EXE execution required."""
from hashlib import sha256
from pathlib import Path

from dadan import VERSION

HERO_FILES = ('assets/heroes/index.json', 'assets/heroes/aliases.json')


def resource_files(root: Path):
    yield root / 'dadan/game/riotgames.pem'
    yield from (root / name for name in HERO_FILES)
    yield from (p for p in (root / 'ui').rglob('*') if p.is_file() and p.suffix != '.qmlc')


def fingerprint(root: Path) -> str:
    files = [root / name for name in ('Dadan.spec', 'main.py', 'requirements.txt',
                                      'tools/build_identity.py')]
    files.extend((root / 'dadan').rglob('*.py'))
    files.extend(resource_files(root))
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(root).as_posix().encode('utf-8') + b'\0')
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def version_info(root, name, source_digest=None):
    from PyInstaller.utils.win32 import versioninfo as vi
    version = (*map(int, VERSION.split('.')), 0)
    fields = dict(FileDescription=name, ProductName=name, FileVersion=VERSION,
                  ProductVersion=VERSION, OriginalFilename=name + '.exe',
                  SourceSHA256=source_digest or fingerprint(root))
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=version, prodvers=version),
        kids=[vi.StringFileInfo([vi.StringTable('080404B0', [
            vi.StringStruct(key, value) for key, value in fields.items()])]),
              vi.VarFileInfo([vi.VarStruct('Translation', [0x0804, 1200])])])


def check_executable(executable, root):
    import pefile
    with pefile.PE(str(executable)) as image:
        tables = [table.entries for group in getattr(image, 'FileInfo', [])
                  for item in group for table in getattr(item, 'StringTable', [])]
    if len(tables) != 1 or any(tables[0].get(k) != VERSION.encode('ascii')
                               for k in (b'FileVersion', b'ProductVersion')):
        raise ValueError(f'构建版本缺失或与源码 {VERSION} 不一致，请重新构建')
    if tables[0].get(b'SourceSHA256') != fingerprint(root).encode('ascii'):
        raise ValueError('应用源码或资源已变更，请重新构建')
