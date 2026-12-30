"""AI controls; credentials stay with the provider CLIs."""
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import time
import uuid

from launcher_backend import active_local_model, selected_ai, ollama, downloaded_local_models, valid_model, selection_file


def provider_command(provider, action):
    if provider not in ("codex", "claude") or action not in ("login", "logout"):
        raise ValueError("Unsupported account action")
    command = [str(Path.home() / f".local/bin/{provider}")]
    return command + (["auth"] if provider == "claude" else []) + [action]


def codex_account(binary):
    # Read JSON lines without a buffered readline hiding later replies from select().
    process = subprocess.Popen([binary, "app-server"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    buffer = b""
    request_id = 0

    def request(method, params=None):
        nonlocal buffer, request_id
        request_id += 1
        message = {"id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        process.stdin.write(json.dumps(message).encode() + b"\n")
        process.stdin.flush()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if b"\n" not in buffer:
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                data = os.read(process.stdout.fileno(), 65536)
                if not data:
                    raise RuntimeError("Provider disconnected")
                buffer += data
                if len(buffer) > 2_000_000:
                    raise RuntimeError("Provider response too large")
                continue
            line, buffer = buffer.split(b"\n", 1)
            reply = json.loads(line)
            if reply.get("id") == request_id:
                if "error" in reply:
                    raise RuntimeError("Provider request unavailable")
                return reply["result"]
        raise TimeoutError("Provider did not respond")

    try:
        request("initialize", {"clientInfo": {"name": "infinity_config", "version": "1.0"}})
        process.stdin.write(b'{"method":"initialized"}\n')
        process.stdin.flush()
        account = request("account/read", {"refreshToken": False}).get("account")
        result = {"account": account, "limits": {}, "usage": {}}
        if account and account.get("type") == "chatgpt":
            for key, method in (("limits", "account/rateLimits/read"), ("usage", "account/usage/read")):
                try:
                    result[key] = request(method)
                except RuntimeError:
                    pass  # Older CLIs may not support usage yet.
        return result
    finally:
        selector.close()
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdin.close()
        process.stdout.close()


def provider_status(provider):
    binary = str(Path.home() / f".local/bin/{provider}")
    if provider == "codex":
        return codex_account(binary)
    if provider != "claude":
        raise ValueError("Unknown provider")
    result = subprocess.run([binary, "auth", "status"], capture_output=True, text=True, timeout=20)
    if result.returncode not in (0, 1):
        raise RuntimeError("Provider status unavailable")
    status = json.loads(result.stdout)
    if not isinstance(status.get("loggedIn"), bool):
        raise ValueError("Invalid provider status")
    return {"account": {"email": status.get("email"), "type": status.get("authMethod"),
                        "planType": status.get("subscriptionType")} if status["loggedIn"] else None}


def local_status(home=None):
    home = Path(home or Path.home())
    active = active_local_model(home)
    models = downloaded_local_models()
    model = active or next(iter(models), None)
    if model is None:
        raise RuntimeError("No downloaded local models")
    return {'model': model, 'models': models, 'active': active, **model_parameters(model)}


def model_parameters(model):
    details = ollama('show', {'model': model})
    parameters = {}
    for line in details.get('parameters', '').splitlines():
        fields = line.split()
        if len(fields) == 2:
            parameters[fields[0]] = fields[1]
    return {'context': int(parameters.get('num_ctx', 65536)),
            'output': max(1, int(parameters.get('num_predict', 8192))),
            'temperature': float(parameters.get('temperature', 0.8))}


def select_local(model, context, output, temperature, home=None, *, ready=None):
    if not valid_model(model) or not 512 <= context <= 262144 or not 1 <= output <= context or not 0 <= temperature <= 2:
        raise ValueError('Invalid model settings')
    home = Path(home or Path.home())
    previous = active_local_model(home)
    ollama('show', {'model': model})
    # A new alias preserves the working model if creation or selection fails.
    alias = f'infinity-config-{os.getuid()}-{uuid.uuid4().hex}'
    ollama('create', {'model': alias, 'from': model, 'stream': False,
                     'parameters': {'num_ctx': context, 'num_predict': output, 'temperature': temperature}}, timeout=300)
    try:
        if ready:
            ready(alias)
        set_active(alias, previous, home)
    except Exception:
        if active_local_model(home) != alias:
            try:
                ollama('delete', {'model': alias}, method='DELETE', timeout=5)
            except (OSError, ValueError, RuntimeError):
                pass
        raise


def set_active(alias, previous, home):
    marker = selection_file(home)
    if active_local_model(home) != previous:
        raise RuntimeError('The local AI selection changed while saving')
    marker.parent.mkdir(parents=True, exist_ok=True)
    temporary = marker.with_suffix('.config-tmp')
    temporary.write_text(alias + '\n')
    temporary.replace(marker)
    if previous is None and marker.name == "local-ai-model" and shutil.which("gapplication"):
        subprocess.run(["gapplication", "action", "com.infinityos.GhosTTY", "refresh-cli-tabs"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def import_model(filename):
    import tempfile
    path = Path(filename).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() != '.gguf' or any(c in str(path) for c in '\n\r"'):
        raise ValueError('Choose a GGUF model file')
    from launcher_backend import ollama_binary
    binary = ollama_binary()
    if not binary:
        raise RuntimeError('Ollama is unavailable')
    name = 'infinity-import-' + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix='infinity-model-') as directory:
        modelfile = Path(directory) / 'Modelfile'
        modelfile.write_text(f'FROM "{path}"\n')
        subprocess.run([binary, 'create', name, '-f', str(modelfile)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3600,
                       env=dict(os.environ, OLLAMA_HOST="http://127.0.0.1:11434"))
    return name
