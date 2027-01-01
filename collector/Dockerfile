FROM python:3.15.3-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b
# Require patched system libraries while the pinned base catches up.
RUN apk upgrade --no-cache libcrypto3 libssl3 busybox busybox-binsh ssl_client sqlite-libs \
    && apk add --no-cache \
        'libcrypto3>=3.5.9-r2' 'libssl3>=3.5.9-r2' \
        'busybox>=1.38.0-r12' 'busybox-binsh>=1.38.0-r12' 'ssl_client>=1.38.0-r12' \
        'sqlite-libs>=3.54.1-r1'
# The collector uses only the standard library; packaging tools and their bundled
# dependencies are not needed in the runtime.
RUN python -m pip uninstall --yes pip setuptools \
    && python -c "import ensurepip,pathlib,shutil; shutil.rmtree(pathlib.Path(ensurepip.__file__).parent)"
# End of the shared legacy runtime
WORKDIR /app
COPY worker/collector.py /app/collector.py
COPY collector/version.json /tmp/collector-version.json
RUN python -c "import json,pathlib,re; v=json.loads(pathlib.Path('/tmp/collector-version.json').read_text()); assert re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)',v['version']); assert type(v['protocol']) is int and 0<v['protocol']<65536; p=pathlib.Path('/app/collector.py'); s=p.read_text(); assert '__COLLECTOR_VERSION__' in s and '__COLLECTOR_PROTOCOL__' in s; p.write_text(s.replace('__COLLECTOR_VERSION__',v['version']).replace('__COLLECTOR_PROTOCOL__',str(v['protocol']))); p.chmod(0o444)" \
    && rm /tmp/collector-version.json
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
CMD ["python", "-u", "/app/collector.py"]
