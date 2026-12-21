"""STEP 12. 로컬 ChromaDB를 만들고 저장 대상과 현재 저장 건수를 확인한다."""
import json
from pathlib import Path

import chromadb

base_dir = Path(__file__).resolve().parents[2]
records_path = base_dir / "data" / "processed" / "records.json"
db_path = base_dir / "storage" / "Vector Database"

# 우선 기본 필기만 검색 대상으로 선택
records = json.loads(records_path.read_text(encoding="utf-8"))
selected = [r for r in records if r["metadata"]["group"] == "기본"]

# 프로그램 종료 후에도 남는 로컬 저장소
client = chromadb.PersistentClient(path=str(db_path))

# 같은 이름의 컬렉션이 있으면 다시 연다.
# 임베딩은 다음 단계에서 직접 계산해 전달할 예정이다.
collection = client.get_or_create_collection(
    name="learning_notes",
    embedding_function=None
)

print(f"컬렉션: {collection.name}")
print(f"저장 대상: {len(selected)}개")
print(f"현재 저장: {collection.count()}개")
