FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY locks/runtime/requirements.txt ./requirements.lock.txt
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock.txt && pip check
RUN python -m pip check && python -m pip uninstall -y pip && python -c "import ensurepip,pathlib,shutil; p=pathlib.Path(ensurepip.__file__).parent; assert p.name == 'ensurepip'; shutil.rmtree(p)" && python -c "import importlib.util as u; assert u.find_spec('pip') is None and u.find_spec('ensurepip') is None"
COPY flowops/ flowops/
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","uvicorn","flowops.api:factory","--factory","--host","0.0.0.0","--port","8080","--limit-concurrency","32","--no-access-log","--no-proxy-headers"]
