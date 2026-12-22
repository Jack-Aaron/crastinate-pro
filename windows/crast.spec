from pathlib import Path

a = Analysis(['frozen.py'], pathex=[str(Path(SPECPATH).parent / 'bin')])
pyz = PYZ(a.pure)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name='crast', console=True)
worker = EXE(pyz, a.scripts, [], exclude_binaries=True, name='crast-worker', console=False)
app = COLLECT(cli, worker, a.binaries, a.datas, name='crast')
