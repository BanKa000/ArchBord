import base64, hashlib, io, tarfile, textwrap
from pathlib import Path
src=Path("suite-build")
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode="w:gz") as t:
    for p in sorted((src/"content").rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            t.add(p,arcname=p.relative_to(src/"content"))
data=buf.getvalue()
out=Path("install-arch-studio.sh")
out.write_text((src/"header").read_text()+"\n".join(textwrap.wrap(base64.b64encode(data).decode(),76))+"\nARCH_STUDIO_PAYLOAD\n"+f'printf "%s  %s\\n" "{hashlib.sha256(data).hexdigest()}" "$payload/package.tar.gz" | sha256sum --check --status\n'+'tar -xzf "$payload/package.tar.gz" -C "$payload"\n(cd "$payload" && bash ./install "$@")\n')
out.chmod(0o755)
