# Learning Storage

노션에서 내보낸 Markdown 필기를 단원별로 읽고, 설명과 실습 코드를 검색에 쓸 수 있게 정리하는 Python 프로젝트입니다.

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
```

| 파일 | 처리 내용 | 결과 |
| --- | --- | --- |
| `loader.py` | 본문과 코드를 단원별로 정리하고 저장 전후 데이터 비교 | `data/processed/documents.json` |
| `chunker.py` | 소단원과 실습 설명을 기준으로 분할 | `data/processed/chunks.json` |
| `prepare_records.py` | 검색용 텍스트, 고유 ID, 출처와 분류 정보 생성 | `data/processed/records.json` |
| `setup_chroma.py` | 기본 필기 수 확인 및 컬렉션 생성 또는 열기 | `storage/chroma_db/` |

처음 만든 `learning_notes` 컬렉션의 저장 건수는 0입니다. 필기를 변경하면 앞의 세 스크립트를 다시 실행해 JSON을 갱신합니다.

## 공개 범위

현재 Git은 코드 네 개와 README, AGENTS, PROGRESS, CHANGELOG, requirements.txt, .gitignore만 추적하도록 설정했습니다. 새 소스 파일을 추가할 때는 `.gitignore`에 공개할 파일을 명시하고 `git diff --cached --name-only`로 커밋 대상을 확인하세요. 원본과 가공 데이터, 이미지, 인증 정보 및 로컬 DB는 비공개로 보관하세요.
