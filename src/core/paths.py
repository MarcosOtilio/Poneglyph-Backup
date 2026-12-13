import os
import pathlib
import re
import sys


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def base_dir() -> str:
    """Pasta dos dados do app: ao lado do executável ou, em desenvolvimento, a raiz do projeto."""
    if is_packaged():
        return str(pathlib.Path(sys.executable).resolve().parent)
    return str(pathlib.Path(__file__).resolve().parent.parent.parent)


def assets_dir() -> str:
    if is_packaged():
        return str(pathlib.Path(sys._MEIPASS) / "assets")
    return str(pathlib.Path(__file__).resolve().parent.parent / "assets")


def db_package_name(profile_name: str) -> str:
    """Nome do perfil como aparece nos pacotes .pgb (mesma regra das versões 2.x)."""
    return "".join(c for c in profile_name if c.isalnum() or c in (" ", "-", "_")).strip() or "perfil"


def file_package_name(profile_name: str) -> str:
    """Nome do perfil como aparece nos pacotes .pgb-files."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", profile_name).strip() or "perfil"
