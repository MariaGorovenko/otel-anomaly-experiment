"""1.1.A. Чтение исходных данных"""
from pathlib import Path
from zipfile import ZipFile
import json


def find_archives(directory: Path) -> list[Path]:
    # Находим и сортируем ZIP-архивы.
    return sorted(directory.glob("*.zip"))


def read_metadata(archive_path: Path) -> dict:
    # Формируем путь к метаданным внутри архива.
    member = f"{archive_path.stem}/metadata.json"

    with ZipFile(archive_path, "r") as archive:
        with archive.open(member) as file:
            return json.load(file)


def iter_jsonl(archive_path: Path, filename: str):
    # Возвращаем только JSON-объекты без номеров строк.
    for _, batch in iter_jsonl_numbered(archive_path, filename):
        yield batch


def iter_jsonl_numbered(archive_path: Path, filename: str):
    # Формируем путь к файлу внутри ZIP.
    member = f"{archive_path.stem}/{filename}"
    # Открываем ZIP-архив.
    with ZipFile(archive_path, "r") as archive:
        with archive.open(member) as file:
            # Читаем файл построчно с помощью enumerate().
            for line_number, line in enumerate(file, start=1):
                # Пропускаем пустые строки.
                if not line.strip():
                    continue
                # Возвращаем номер строки и JSON-объект.
                yield line_number, json.loads(line)