"""部署設定的結構檢查:compose、Dockerfile、.env.example。

這些錯誤在 `docker compose up` 時**不會**報錯(例如 DB 曝了 port、上錯網路),
只能靠靜態檢查擋。
"""

import re
from pathlib import Path

import yaml

from app.config import Settings

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]


def _networks(svc: dict) -> set[str]:
    nets = svc.get("networks", [])
    return set(nets.keys() if isinstance(nets, dict) else nets)


def test_service_and_container_names():
    # 不叫 web:PLM 的服務也叫 web,同一個 cats-edge 上會撞名(rf-workorder T64 教訓)。
    assert SERVICES["apppulse-web"]["container_name"] == "apppulse-web"
    assert SERVICES["apppulse-pg"]["container_name"] == "apppulse-pg"


def test_no_published_ports():
    # 只有 gateway 對外;web 只 expose,DB 完全不曝。
    for name, svc in SERVICES.items():
        assert "ports" not in svc, f"{name} 不得對主機發布 port"


def test_networks():
    assert _networks(SERVICES["apppulse-web"]) == {"cats-edge", "apppulse-internal"}
    assert _networks(SERVICES["apppulse-pg"]) == {"apppulse-internal"}
    assert COMPOSE["networks"]["cats-edge"]["external"] is True
    assert COMPOSE["networks"]["apppulse-internal"].get("internal") is True


def test_postgres_15():
    assert re.match(r"postgres:15(\.|-|$)", SERVICES["apppulse-pg"]["image"])


def test_healthcheck_and_restart_everywhere():
    for name, svc in SERVICES.items():
        assert "healthcheck" in svc, f"{name} 缺 healthcheck"
        assert svc.get("restart") == "unless-stopped", f"{name} 缺 restart policy"


def test_web_waits_for_healthy_db():
    assert SERVICES["apppulse-web"]["depends_on"]["apppulse-pg"]["condition"] == "service_healthy"


def test_dockerfile_is_multistage():
    froms = re.findall(r"^FROM ", (ROOT / "Dockerfile").read_text(), re.M)
    assert len(froms) >= 2


def test_env_example_lists_every_variable():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    declared = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", example, re.M))
    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", compose_text))
    assert used <= declared, f".env.example 缺:{sorted(used - declared)}"


def test_env_example_covers_settings():
    # Settings 的每個欄位都要能從 .env.example 看出怎麼設(直接列,或由 compose 組出)。
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for field in Settings.model_fields:
        env = f"APPPULSE_{field.upper()}"
        assert env in example or env in compose_text, f"{env} 未在 .env.example 或 compose 出現"


def test_env_file_is_gitignored():
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in ignored


def test_dev_login_never_enabled_in_compose():
    env = SERVICES["apppulse-web"]["environment"]
    assert "APPPULSE_DEV_LOGIN" not in env


def test_uploads_on_named_volume():
    assert "apppulse-uploads:/data/uploads" in SERVICES["apppulse-web"]["volumes"]
    assert "apppulse-uploads" in COMPOSE["volumes"]
