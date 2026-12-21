# Learning Storage

노션에서 내보낸 Markdown 필기를 단원별로 정리하고, 질문과 의미가 가까운 설명과 실습 코드를 찾는 Python 프로젝트입니다.

## 다른 PC에서 이어가기

이미 프로젝트가 있다면 해당 폴더를 Codex에서 열고 **작업 이어서 진행해줘**라고 입력합니다. 저장소를 다시 복제할 필요가 없습니다.

- [AGENTS.md](AGENTS.md)는 최신 코드 확인, 실습 진행, 안전한 마무리 절차를 설명합니다.
- [PROGRESS.md](PROGRESS.md)는 마지막 검증 결과와 다음 작업을 기록합니다.
- [CHANGELOG.md](CHANGELOG.md)는 주요 변경 사항을 최신순으로 정리합니다.

단계가 끝나면 공개 가능한 변경을 GitHub에 반영했는지 확인합니다. 중간에 자리를 옮길 때는 **오늘 작업 마무리해줘**라고 요청하세요. 새 PC에서는 Git과 Python을 준비하고 처음 푸시할 때 GitHub 인증이 필요할 수 있습니다.

## 시작하기

Windows PowerShell과 Python 3.14 환경에서 확인했습니다. 저장소를 복제한 뒤 프로젝트 폴더에서 실행합니다.

```powershell
git clone https://github.com/kangshinhyeong/Learning_Storage.git
cd Learning_Storage
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 입력 준비

개인 필기는 저장소에서 제외했습니다. 노션의 Markdown 내보내기 결과를 날짜별로 `data/raw/YYYY-MM-DD/`에 넣습니다. 파일명과 이미지 상대 경로를 유지하세요.

- 한 날짜 폴더 안에 Markdown 파일과 첨부 이미지를 둡니다.
- 대단원은 `### `, 소단원은 `#### `으로 시작합니다. 코드 블록은 백틱 3개로 감쌉니다.
- 공지와 개인 정리는 필기에 적힌 문구로 구분합니다. 다른 필기 양식에는 분류 규칙을 조정해야 할 수 있습니다.

## 실행 순서

```powershell
.\.venv\Scripts\python.exe loader.py
.\.venv\Scripts\python.exe chunker.py
.\.venv\Scripts\python.exe prepare_records.py
.\.venv\Scripts\python.exe setup_chroma.py
.\.venv\Scripts\python.exe embed_records.py
```

| 파일 | 처리 내용 | 결과 |
| --- | --- | --- |
| `loader.py` | 본문과 코드를 단원별로 정리하고 저장 전후 데이터 비교 | `data/processed/documents.json` |
| `chunker.py` | 소단원과 실습 설명을 기준으로 분할 | `data/processed/chunks.json` |
| `prepare_records.py` | 검색용 텍스트, 고유 ID, 출처와 분류 정보 생성 | `data/processed/records.json` |
| `setup_chroma.py` | 기본 필기 수 확인 및 컬렉션 생성 또는 열기 | `storage/chroma_db/` |
| `embed_records.py` | 기본 필기 임베딩과 중복 방지 | `learning_notes` 컬렉션 |
| `search_notes.py` | 질문을 임베딩하고 유사한 기본 필기 검색 | 순위, 코사인 유사도, 본문, 출처 |

## 로컬 임베딩

처음 만든 learning_notes 컬렉션은 비어 있습니다. embed_records.py는 기본 필기만 선택해 제목을 포함한 본문과 출처 정보, 384차원 벡터를 저장합니다.

- 첫 실행 때 [다국어 E5 모델](https://huggingface.co/intfloat/multilingual-e5-small)과 토크나이저를 storage/e5에 내려받습니다(약 487 MB). 이후에는 오프라인으로 실행할 수 있습니다. ONNX Runtime이 CPU에서 처리하며 API 키가 필요 없습니다.
- 필기에는 passage 접두어를 붙입니다. 512토큰을 넘으면 나눠서 처리한 뒤 토큰 수로 가중 평균하고 정규화합니다. 원래 ID와 본문은 유지합니다.
- 필기를 수정하면 앞의 세 스크립트로 JSON을 갱신하고 embed_records.py를 실행합니다. 새 ID는 추가하고 같은 ID의 변경 사항은 갱신합니다. 변화가 없으면 계산을 건너뜁니다. 기본 목록에서 기존 ID가 사라지면 자동 삭제 없이 중단합니다.

## 유사도 검색

STEP 13을 마친 뒤 프로젝트 폴더에서 실행합니다. 모델과 DB가 준비된 PC에서는 오프라인으로 검색할 수 있습니다.

```powershell
.\.venv\Scripts\python.exe search_notes.py
```

- 질문을 입력하면 같은 E5 모델로 질문 벡터를 만들고, 같은 모델 버전으로 저장한 기본 필기 중 가까운 3건을 표시합니다. 빈 줄을 입력하면 종료합니다.
- 날짜와 단원, 본문 미리보기, 노션 링크를 확인할 수 있습니다. 링크가 없으면 원본 파일 경로를 표시합니다. 실행 명령 끝에 `--full`을 붙이면 검색된 조각의 본문 전체를 볼 수 있습니다.
- 코사인 유사도는 클수록 두 벡터의 방향이 가깝습니다. 필기와 질문을 모두 단위 벡터로 정규화했으므로 ChromaDB가 반환한 제곱 L2 거리를 `1 - 거리 / 2`로 환산합니다. 질문과 관련이 적어도 순위가 매겨지므로 본문을 함께 확인하세요.

## 공개 범위

현재 Git은 코드 여섯 개와 README, AGENTS, PROGRESS, CHANGELOG, requirements.txt, .gitignore만 추적하도록 설정했습니다. 새 소스 파일을 추가할 때는 `.gitignore`에 공개할 파일을 명시하고 `git diff --cached --name-only`로 커밋 대상을 확인하세요. 원본과 가공 데이터, 이미지, 인증 정보 및 로컬 DB는 비공개로 보관하세요.
