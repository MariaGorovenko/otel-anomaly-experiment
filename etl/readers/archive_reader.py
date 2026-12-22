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
    # Формируем путь к файлу внутри архива.
    member = f"{archive_path.stem}/{filename}"

    # Открываем архив без распаковки его содержимого.
    with ZipFile(archive_path, "r") as archive:
        with archive.open(member) as file:

            for line in file:
                if not line.strip():
                    continue

                # Передаем один JSON-объект на обработку.
                yield json.loads(line)