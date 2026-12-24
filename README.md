# Learn-in Crew

> **러닝크루** · 우리가 함께 배운 개념으로 코드와 구조를 설계하는 코딩 어시스턴트

위 소개는 최종 목표입니다. 현재는 필기와 실습 코드 검색까지 구현했고, 답변을 생성하는 LLM은 아직 연결하지 않았습니다.

노션에서 내보낸 Markdown 필기를 단원별로 정리하고, 질문과 의미가 가까운 설명과 실습 코드를 찾는 Python 프로젝트입니다.

## 폴더 구성

- `task/`에는 실습 단계별 Python 코드를 둡니다. 01~11은 Markdown 처리, 12~13은 벡터화, 14~15는 검색, 15-1~15-7은 Notion 수집부터 자동 갱신까지 담당합니다.
- `docs/`에는 진행 상황과 변경 이력을 둡니다. 목표, 요구사항, 구조, 결정과 실험 기록은 로컬에서 관리하며 저장소에는 포함하지 않습니다. 프로젝트 루트에서 아래 명령을 실행하세요.
- `data/Object Store/`는 원본을, `data/processed_notion/`은 정제 결과를 보관합니다.
- `storage/Vector Database/`는 벡터 DB, `storage/Data Catalog/`는 수집 시각별 카탈로그입니다.

다른 PC에서 예전 경로의 비공개 자료를 복원하면 먼저 이름과 저장된 출처 경로를 확인하세요. Git은 로컬 DB와 필기를 옮기지 않습니다. 기존 DB를 보존하고 새 경로에서 STEP 15-4부터 15-6까지 재구성할 수 있습니다.

## 다른 PC에서 이어가기

이미 프로젝트가 있다면 해당 폴더를 Codex에서 열고 **작업 이어서 진행해줘**라고 입력합니다. 저장소를 다시 복제할 필요가 없습니다.

- [AGENTS.md](AGENTS.md)는 최신 코드 확인, 실습 진행, 안전한 마무리 절차를 설명합니다.
- [docs/PROGRESS.md](docs/PROGRESS.md)는 마지막 검증 결과와 다음 작업을 기록합니다.
- [docs/CHANGELOG.md](docs/CHANGELOG.md)는 주요 변경 사항을 최신순으로 정리합니다.

단계가 끝나면 공개 가능한 변경을 GitHub에 반영했는지 확인합니다. 중간에 자리를 옮길 때는 **오늘 작업 마무리해줘**라고 요청하세요. 새 PC에서는 Git과 Python을 준비하고 처음 푸시할 때 GitHub 인증이 필요할 수 있습니다.

## 시작하기

Windows PowerShell과 Python 3.14 환경에서 확인했습니다. 저장소를 복제한 뒤 프로젝트 폴더에서 실행합니다.

```powershell
git clone https://github.com/kangshinhyeong/Learning_Storage.git
cd Learning_Storage
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Notion 연결 점검 (선택)

기존 Markdown 실습은 토큰 없이 진행할 수 있습니다. API 연결 점검에는 개인 PC에 보관한 승인 목록 `data/notion/approved_pages.json`이 필요합니다. 승인 목록의 하위 페이지 ID·제목과 지정된 상위 페이지까지의 경로를 대조합니다. 이 점검 명령은 새 페이지를 추가하지 않으며, 새 필기는 STEP 15-7 갱신에서 추가합니다.

1. [Notion 개발자 포털](https://app.notion.com/developers/connections)에서 해당 워크스페이스에 API token 방식의 연결을 만듭니다. [공식 연결 안내](https://developers.notion.com/guides/connections-and-tokens/internal-connections)를 참고하세요.
2. Configuration에서 콘텐츠 읽기만 선택합니다. 토글 안에 있는 페이지는 상위 블록도 읽을 수 있어야 합니다. Content access에서 상위 페이지에 권한을 주면 하위에도 적용됩니다. 프로그램이 점검할 페이지는 승인 목록으로 제한합니다.
3. 다음 명령으로 먼저 로컬 목록을 검사한 뒤, 두 번째 명령이 입력을 요청할 때만 토큰을 붙여넣습니다. 토큰을 채팅·소스·명령행 인자에 넣지 마세요.

```powershell
.\.venv\Scripts\python.exe task/step_15_01_03_collect/check_notion.py --offline
.\.venv\Scripts\python.exe task/step_15_01_03_collect/check_notion.py
```

프로그램은 전용 환경 변수 `NOTION_CAMPUS_TOKEN`이 설정된 경우 그 값을 우선 사용합니다. 토큰은 파일에 저장하지 않습니다. 승인된 ID로 [페이지 속성](https://developers.notion.com/reference/retrieve-a-page)을 조회하고 ID·제목·휴지통 상태를 대조합니다. [토글 등 상위 블록](https://developers.notion.com/reference/parent-object)이 있으면 해당 블록의 부모를 따라가 처음 만나는 페이지가 지정된 루트인지 확인합니다. 블록 응답에서 상위 경로만 일시적으로 보관하며 필기 본문과 첨부파일은 수집하지 않습니다.

완료된 점검 결과는 `storage/notion_access.json`에만 기록합니다. 페이지 조회 성공 수와 수집 가능한 수를 구분합니다. 휴지통 항목은 수집하지 않습니다. 수집 대상에서 뺀 ID는 비공개 목록의 `excluded_ids`에 기록합니다. 활성 목록과 `approved_count`가 다르거나 제외한 ID가 섞이면 요청하기 전에 중단합니다. 재확인 항목이 있으면 권한과 위치, 제목을 점검하세요. 접근 확인 시각과 수정 시각은 실제 수집 완료 시각과 별개입니다. 다른 PC에서는 공개 저장소와 별도로 비공개 목록을 복원해야 합니다.

## Notion 원본 수집과 검증

STEP 15-3의 저장본은 `data/Object Store/<수집 시각>/`에 둡니다. 기존 `data/raw/`, 전처리 JSON, 검색 DB는 변경하지 않습니다. 날짜별로 Markdown과 변환 전 본문 `source.txt`, 첨부파일을 보관합니다. 날짜 범위는 첫날 폴더와 목록의 날짜 배열로 표시합니다. 날짜가 없는 노트는 `topics`에 둡니다.

아래 명령은 최근 완료한 저장본의 승인 ID, 원문과 Markdown의 해시, 코드 블록, 첨부파일과 링크를 오프라인에서 검증합니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_01_03_collect/collect_notion.py --verify
```

- `--api`는 승인 목록과 토큰으로 새로운 저장본을 만듭니다. 이 옵션은 수집할 때만 사용합니다. [Notion Markdown API](https://developers.notion.com/reference/retrieve-page-markdown)로 읽기 전에 해당 페이지의 상태와 상위 경로를 다시 확인합니다. 본문이 잘리거나 첨부 주소를 확인할 수 없으면 완료 처리를 중단합니다.
- `--connector`는 연결된 Notion에서 별도로 받은 비공개 전송 자료를 입력으로 받습니다. 이번 최초 수집에 사용했습니다. 실제 저장을 검증한 임시 전송 자료는 정리했습니다.
- `manifest.json`에서 기존 페이지와의 코드·이미지 대조 결과, 원본 위치, 첨부파일과 미지원 블록 수를 확인합니다. 빈 파일 블록과 별칭은 원문에 남겨 두고 다른 페이지는 자동으로 따라가지 않습니다.
- 수집이 끝나도 검색 대상이 자동으로 바뀌지 않습니다.

## STEP 15-4 저장본 정제

현재 승인 목록, 최신 수집 폴더와 로컬 E5 토크나이저가 필요합니다. 아래 명령은 로컬 파일만 읽으며 Notion을 호출하거나 벡터를 저장하지 않습니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_04_clean/clean_notion.py
```

`data/processed_notion/<수집 시각>/`에 다음 파일을 만듭니다. 같은 저장본으로 다시 실행하면 해당 폴더의 정제 파일을 갱신합니다.

- `documents.json`에 단원별 본문, 날짜, 이미지 위치, 제외한 일정·공지 범위를 기록합니다.
- `chunks.json`에 설명과 코드, 출처, 원문 줄 범위와 토큰 수를 남깁니다. 긴 코드 블록은 임베딩 단계에서 분할합니다.
- `records.json`에 검색용 텍스트와 메타데이터를 저장합니다. 코드·명령으로 추정한 조각에만 `has_code`를 표시합니다. 실행 여부는 판단하지 않습니다.
- `report.md`에서 문서별 건수, 기존 자료와의 차이, 보충·보류 사유를 확인합니다.

현재 기준은 기본 744건, 보충 89건, 보류 29건입니다. 개인 정리와 수업 확인이 어려운 자료, 날짜 없는 주제 노트는 보충으로 분류합니다. 미학습 표시나 안내만 있는 조각 등은 보류합니다. 이메일과 Git 사용자 이름을 일부 가리지만 모든 개인정보를 제거하는 기능은 없습니다. 산출물 전체를 비공개로 보관하세요.

## STEP 15-5 Notion 기본 자료 임베딩

STEP 15-4를 마친 뒤 아래 명령을 실행합니다. 기존 STEP 13의 로컬 E5 모델을 재사용합니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_05_embed/embed_notion.py
.\.venv\Scripts\python.exe task/step_15_05_embed/embed_notion.py --verify
```

- 최신 저장본의 승인 목록과 정제 결과를 대조합니다. 기본 조각만 `storage/Vector Database/`의 별도 컬렉션 `learning_notes_notion_<수집 시각>`에 저장합니다. 기존 `learning_notes`와 검색 명령은 그대로 유지됩니다.
- 512토큰을 넘으면 나눠서 임베딩하고 토큰 수에 따라 가중 평균을 구한 뒤 정규화합니다. 조각마다 384차원 벡터를 하나씩 저장합니다. 새 컬렉션의 코사인 유사도는 1에서 반환 거리를 뺀 값입니다.
- 같은 저장본으로 재실행하면 빠진 ID만 추가합니다. 저장된 본문, 메타데이터 또는 모델 버전이 다르면 기존 자료를 보존하고 중단합니다.
- `--verify`는 임베딩을 새로 계산하지 않고 ID, 본문, 메타데이터, 벡터 차원과 길이를 확인합니다. 현재 기준은 저장 744건, 재실행 시 신규 0건입니다.

## STEP 15-6 스토리지 통합 점검

```powershell
.\.venv\Scripts\python.exe task/step_15_06_catalog/catalog_notion.py
.\.venv\Scripts\python.exe task/step_15_06_catalog/catalog_notion.py --verify
```

첫 명령은 최신 저장본을 다시 정제해 STEP 15-4의 파일과 대조하고, STEP 15-5의 컬렉션을 읽어 카탈로그와 보고서를 만듭니다. 두 번째 명령은 파일을 교체하지 않고 변경 여부를 확인합니다. 다른 PC에서도 원본과 임베딩을 복구한 뒤 카탈로그를 로컬에서 생성하세요.

| 역할 | 경로 | 구성 |
| --- | --- | --- |
| Object Store | `data/Object Store/<수집 시각>/` | 로컬 파일로 원문, Markdown, 이미지와 검증 목록을 보관합니다. |
| Vector Database | `storage/Vector Database/` | 수집 시각별 컬렉션에 기본 자료의 ID, 검색 본문, 출처 정보와 벡터를 저장합니다. |
| Data Catalog | `storage/Data Catalog/<수집 시각>/` | `catalog.json`에 문서와 조각의 관계를, `report.md`에 문서별 점검 결과를 기록합니다. |

검색 결과 ID로 카탈로그의 `records`를 조회하면 원본 Markdown의 시작 줄과 끝 줄이 나옵니다. 줄 번호는 1부터 세며 양 끝을 포함합니다. `page_id`로 `sources`를 조회하면 원문, 첨부 위치와 해당 문서의 모든 조각 ID를 확인할 수 있습니다. 조각 밖의 이미지에는 원본 줄만 기록합니다.

현재 원본 35개에서 862건을 만들었고, 기본 744건은 DB에 저장했습니다. 나머지 118건은 카탈로그에 분류 사유와 함께 남겼습니다. 검증 명령은 벡터를 다시 추론하지 않고 차원, 길이와 기존 카탈로그에 기록한 벡터 해시를 대조합니다. 기본 검색은 완료된 Notion 저장본을 사용하고 기존 실습 자료 83건은 비교용으로 유지합니다.

## STEP 15-7 Notion 업데이트

새 PC에서는 예약 작업을 별도로 등록해야 합니다. 모의 테스트는 로컬 모델과 임시 DB를 사용합니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_07_update/test_update.py
```

실제 연결은 승인 목록과 토큰이 필요합니다. 터미널의 숨김 입력을 사용하고 토큰을 파일이나 명령 인수에 넣지 마세요. 필요한 동작 하나를 선택하세요.

| 명령 | 동작 |
| --- | --- |
| `.\.venv\Scripts\python.exe task/step_15_07_update/update_notion.py --plan` | 새 필기와 수정된 필기를 찾아 개수와 새 제목을 표시합니다. 본문은 받지 않습니다. |
| `.\.venv\Scripts\python.exe task/step_15_07_update/update_notion.py --once` | 한 번 갱신합니다. |
| `.\.venv\Scripts\python.exe task/step_15_07_update/update_notion.py --watch 60` | 즉시 확인하고 각 실행이 끝난 뒤 60분을 기다립니다. 숫자는 원하는 분 단위로 바꿀 수 있습니다. Ctrl+C 또는 터미널 종료로 중지합니다. |

첫 실행은 기존 연결 도구의 조회 시각을 수집 기준으로 쓸 수 없어 승인된 35개의 본문과 첨부를 새로 받습니다. 이후 변경이 없으면 새 저장본을 만들지 않습니다. 변경이 있으면 해당 필기만 다시 받고 나머지 원본은 로컬에서 복사합니다. 새 저장본 전체를 정제하고, 같은 모델과 ID로 본문이 일치하는 벡터는 재사용합니다.

상위 페이지와 토글 안에서 제목이 `2026년 12월 23일(수)`처럼 날짜로 시작하는 새 필기를 찾아 자동으로 추가합니다. 날짜가 없는 페이지, 제외 목록의 페이지와 본문이 빈 페이지는 건너뜁니다. 목록은 새 저장본 검증이 끝난 뒤에만 바뀝니다. 이미 수집한 필기의 제목을 `2026년 12월 07일(월) ~ 08일(화)`처럼 다른 날짜로 고치면 제목과 학습 날짜를 따라갑니다. 휴지통 이동, 접근 불가, 날짜가 사라진 제목, 수집 중 변경처럼 확인이 필요한 필기만 보류하고 나머지는 갱신합니다. 보류한 기존 필기는 이전 내용으로 계속 검색됩니다. 전체 검증에 실패하면 이전 저장본을 유지합니다. 미완료 후보에는 원본 폴더 옆에 같은 이름의 `.pending` 파일이 남고 기본 실행에서 제외됩니다. 저장본과 컬렉션을 자동 삭제하지 않으므로 디스크 사용량이 늘어날 수 있습니다.

### Windows에서 매일 오전 9시 갱신

이 PC의 작업 스케줄러에 한 번만 등록합니다. 현재 Windows 사용자로 로그인한 상태에서 PC가 켜져 있어야 합니다. 토큰은 채팅이나 명령줄에 넣지 마세요. 사용하는 Windows 계정을 다른 사람과 공유하면 해당 사용자도 자격 증명에 접근할 수 있습니다.

- `.\task\step_15_07_update\schedule_notion.ps1 -Mode Setup`으로 기존 Notion 토큰을 별도 암호 입력창에 한 번 입력하고 Save를 누릅니다. Windows 사용자 계정으로 암호화해 로컬 앱 데이터에 저장합니다. 토큰 교체나 PC 변경 시 다시 설정합니다.
- `.\task\step_15_07_update\schedule_notion.ps1 -Mode Register`는 현재 계정에 예약이 없는 PC에서만 실행합니다. 매일 오전 9시 한 번만 실행하므로 별도로 `--watch`를 켤 필요가 없습니다.
- `.\task\step_15_07_update\schedule_notion.ps1 -Mode Status`로 예약과 설정 여부를 확인합니다. 토큰이 없으면 수집을 건너뜁니다. 실행 상태는 로컬 앱 데이터의 `Learning_Storage/daily-status.txt`에서 확인합니다. 종료 코드 0은 성공, 1은 갱신 중단, 2는 토큰 미설정, 3은 일부 필기 보류입니다.
- 갱신이 중단되면 5분 뒤 한 번 더 시도합니다. 그래도 실패하거나 보류한 필기가 있으면 Windows 알림을 띄우고 같은 폴더의 `daily-errors.log`에 이유를 남깁니다. 같은 보류 내용은 한 번만 알립니다. `-Mode Notify`로 알림 표시를 시험할 수 있습니다.

## 입력 준비

개인 필기는 저장소에서 제외했습니다. 노션의 Markdown 내보내기 결과를 날짜별로 `data/raw/YYYY-MM-DD/`에 넣습니다. 파일명과 이미지 상대 경로를 유지하세요.

- 한 날짜 폴더 안에 Markdown 파일과 첨부 이미지를 둡니다.
- 대단원은 `### `, 소단원은 `#### `으로 시작합니다. 코드 블록은 백틱 3개로 감쌉니다.
- 공지와 개인 정리는 필기에 적힌 문구로 구분합니다. 다른 필기 양식에는 분류 규칙을 조정해야 할 수 있습니다.

## 실행 순서

```powershell
.\.venv\Scripts\python.exe task/step_01_09_load/loader.py
.\.venv\Scripts\python.exe task/step_10_chunk/chunker.py
.\.venv\Scripts\python.exe task/step_11_records/prepare_records.py
.\.venv\Scripts\python.exe task/step_12_13_vectors/setup_chroma.py
.\.venv\Scripts\python.exe task/step_12_13_vectors/embed_records.py
.\.venv\Scripts\python.exe task/step_14_15_search/build_catalog.py
```

| 파일 | 처리 내용 | 결과 |
| --- | --- | --- |
| `loader.py` | 본문과 코드를 단원별로 정리하고 저장 전후 데이터 비교 | `data/processed/documents.json` |
| `chunker.py` | 소단원과 실습 설명을 기준으로 분할 | `data/processed/chunks.json` |
| `prepare_records.py` | 검색용 텍스트, 고유 ID, 출처와 분류 정보 생성 | `data/processed/records.json` |
| `setup_chroma.py` | 기본 필기 수 확인 및 컬렉션 생성 또는 열기 | `storage/Vector Database/` |
| `embed_records.py` | 기본 필기 임베딩과 중복 방지 | `learning_notes` 컬렉션 |
| `build_catalog.py` | 원본 위치와 검색 레코드, DB 저장 여부 대조 | `storage/catalog.json` |
| `search_notes.py` | 관련 필기와 실습 코드 통합 검색 | 본문과 출처, 검색 방식별 순위 |
| `retrieval.py` | BM25 계산, 순위 결합과 실습 코드 선별 | 검색 함수 |
| `evaluate_search.py` | 로컬 평가용 문항과 근거 ID로 검색 비교 | 모드별 순위와 상위 3건 충족 수 |

## 로컬 임베딩

처음 만든 learning_notes 컬렉션은 비어 있습니다. embed_records.py는 기본 필기만 선택해 제목을 포함한 본문과 출처 정보, 384차원 벡터를 저장합니다.

- 첫 실행 때 [다국어 E5 모델](https://huggingface.co/intfloat/multilingual-e5-small)과 토크나이저를 storage/e5에 내려받습니다(약 487 MB). 이후에는 오프라인으로 실행할 수 있습니다. ONNX Runtime이 CPU에서 처리하며 API 키가 필요 없습니다.
- 필기에는 passage 접두어를 붙입니다. 512토큰을 넘으면 나눠서 처리한 뒤 토큰 수로 가중 평균하고 정규화합니다. 원래 ID와 본문은 유지합니다.
- 필기를 수정하면 앞의 세 스크립트로 JSON을 갱신하고 embed_records.py를 실행합니다. 새 ID는 추가하고 같은 ID의 변경 사항은 갱신합니다. 변화가 없으면 계산을 건너뜁니다. 기본 목록에서 기존 ID가 사라지면 자동 삭제 없이 중단합니다.

## 원본과 검색 결과 연결

`build_catalog.py`는 로컬 카탈로그를 만듭니다. 원본 경로로 해당 레코드 ID들을 찾고, ID로 날짜와 단원, 노션 주소, Markdown 시작·끝 줄과 실제 DB 저장 여부를 확인할 수 있습니다. 줄 번호는 1부터 시작하며 양 끝을 포함합니다.

- 기본 필기는 DB의 본문, 출처와 모델 버전까지 확인합니다. 보충·보류 필기도 카탈로그에 기록하며 검색에서 제외합니다.
- 전체 본문을 원문에서 유일하게 찾을 수 없거나 저장 상태가 다르면 기존 카탈로그를 보존하고 중단합니다. 원본을 편집했다면 전처리와 임베딩을 다시 실행한 뒤 검색 프로그램을 재시작하세요.

## 통합 검색

STEP 15-6까지 완료한 뒤 프로젝트 폴더에서 실행합니다. 기본 검색은 시작 시점에 카탈로그가 완성된 최신 Notion 저장본을 사용합니다. 갱신 뒤에는 검색 프로그램을 다시 열어 주세요. 이전 83건을 검색하려면 명령 끝에 `--legacy`를 붙입니다.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py
```

질문을 연속으로 입력할 수 있습니다. 빈 줄로 종료합니다. 본문 전체를 보려면 명령 끝에 `--full`을 붙이세요.

| 모드 | 처리 방식 | 표시 점수 |
| --- | --- | --- |
| `--mode context` (기본값) | 관련 필기와 실습 코드를 함께 표시하고 중복 제거 | 필기·실습 각각의 순위 |
| `--mode hybrid` | E5 벡터 검색과 BM25의 순위를 합쳐 상위 3건을 표시 | RRF |
| `--mode vector` | Notion은 `1 - 거리`, 이전 자료는 `1 - 거리 / 2`로 환산 | 코사인 유사도 |
| `--mode bm25` | 기본 필기의 단어 빈도, 희귀도, 길이로 키워드 일치도 계산 | 가중 BM25 |
| `--mode practice` | 코드·명령으로 분류된 자료에서 최대 3건을 독립 검색 | KURE와 RRF |

- Notion 검색은 시작할 때 카탈로그와 DB의 ID, 본문, 메타데이터를 대조합니다. 원래 질문의 임베딩과 벡터 조회를 필기와 코드 검색에서 공유합니다. 복합 질문은 필요할 때 세부 작업별로 실습 코드를 추가 검색합니다. 필기와 실습 코드를 각각 최대 3건 고르며 조건을 통과한 코드가 없으면 그 사실을 표시합니다.
- `NoteSearch.build_context(question)`는 질문, `hybrid_ids`, `practice_ids`와 중복을 제거한 `evidence`를 반환합니다. 구현 요청은 원문 들여쓰기와 코드 블록을 유지하고, 개념 요청은 필터가 켜져 있으면 코드 블록을 빼고 반환합니다. 미리보기 길이 제한은 화면 출력에만 적용합니다. 출처 경로와 노션 주소는 로컬 카탈로그에서 ID로 조회합니다.
- 이후 코드 생성에서는 두 목록을 함께 사용해 수업에서 다룬 구현 방식을 우선하고 필기에 없는 추가 지식을 구분합니다. 현재는 검색 자료를 만드는 단계까지 구현했습니다. LLM 호출은 없습니다.
- 키워드 검색은 한국어의 조사 일부를 제거하고 두 글자씩 겹쳐 읽습니다. 영문 식별자는 이름과 구성 단어를 모두 사용하고 영문 토큰의 가중치를 2로 둡니다. 검색 프로그램이 시작될 때 기본 필기에서 메모리 색인을 만듭니다.
- RRF는 각 검색에서 매긴 순위에 따라 `1 / (10 + 순위)`를 더합니다. 일치하는 키워드가 없으면 벡터 순서를 유지합니다. 각 모드의 점수는 해당 모드 안에서만 비교하세요.
- 기본 실습 검색은 필기의 상위 단원과 무관하게 실행됩니다. 이전 방식으로 비교하려면 `--section-only`를 지정합니다. `--legacy`는 기존 83건과 단원 기반 검색을 유지합니다.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py --mode practice --full
```

## STEP 15-9 KURE 재정렬

기존 E5와 ChromaDB 환경을 유지하고 재정렬은 별도의 Python 프로세스에서 실행합니다. 아래 명령은 Windows의 NVIDIA GPU 환경용입니다. CPU로만 실행하려면 PyTorch 설치 명령에서 `+cu128`을 빼고 인덱스 끝을 `/cpu`로 바꾸세요.

```powershell
.\.venv\Scripts\python.exe -m venv storage\kure_env
.\storage\kure_env\Scripts\python.exe -m pip install torch==2.11.0+cu128 --index-url https://download.pytorch.org/whl/cu128
.\storage\kure_env\Scripts\python.exe -m pip install transformers==5.5.4
.\.venv\Scripts\python.exe task/step_15_09_rerank/download_model.py
```

통합 검색과 practice 모드는 전용 환경과 모델 파일이 있으면 KURE를 자동으로 사용합니다. `--no-rerank`로 끌 수 있습니다. hybrid 모드에서는 `--rerank`를 지정해 사용합니다. Python에서는 `NoteSearch(rerank=True)`로 켜고 세션이 끝나면 `close()`로 프로세스를 종료합니다. 초기 비교를 재현하기 위해 Python 생성자의 기본값은 False로 유지합니다.

다운로드한 모델은 `storage/kure/`에 보관합니다. 검색 시에는 질문과 상위 30건의 본문을 로컬에서 함께 채점합니다. 단원별 코드 탐색을 위해 나머지 후보는 원래 순서대로 유지합니다. KURE 점수는 원시 로짓이며 RRF 점수와 직접 비교할 수 없습니다. 검색 세션에서 모델은 한 번만 로드합니다.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py --rerank
.\.venv\Scripts\python.exe task/step_15_09_rerank/benchmark.py
```

비공개 비교 자료가 준비된 PC에서만 두 번째 명령을 실행할 수 있습니다. 기존 문항의 번호, 목표 근거, 상위 3건 판정 규칙을 유지합니다. 예열 후 각 문항을 양쪽에서 3회씩 교차 측정합니다. 검색 준비와 모델 로딩, 첫 예열은 측정에서 분리합니다. 결과는 `data/evaluation/kure_benchmark.md`와 JSON에 저장합니다.

측정한 RTX 5060 Laptop GPU에서 FP16의 평균 검색 시간은 575.9ms였습니다. 기존 하이브리드는 70.9ms였습니다. KURE 프로세스와 모델을 처음 준비하는 데 별도로 33.59초가 걸렸습니다. 연속 질문은 로드된 모델을 재사용합니다. CPU에서는 FP32를 사용하며 시간은 기기에 따라 달라집니다.

모델 가중치는 이 저장소에서 재배포하지 않습니다. [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)은 [MIT](https://opensource.org/license/mit), [KURE-Reranker-nano](https://huggingface.co/nlpai-lab/KURE-Reranker-nano)는 [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0)으로 배포됩니다.

## STEP 15-10 실습 코드 독립 검색

- 전체 필기에서 `has_code=True`인 후보만 남기고 이 후보들의 벡터 순위와 전용 BM25 순위를 결합합니다. 기존 벡터와 모델을 재사용합니다.
- 함수명과 제어문에 대응하는 한국어 검색어를 코드 검색용 텍스트에만 붙입니다. 필기 검색과 반환 본문은 유지합니다.
- 실습 상위 15건은 별도로 KURE로 재정렬합니다. 한 질문에서 이미 채점한 동일 ID와 동일 본문의 점수만 재사용합니다. 불필요한 코드 노출을 줄이기 위해 로짓이 0 미만인 결과를 제외합니다. 이 기준은 현재 실습에서 선택한 임시값입니다. KURE를 끄면 키워드가 일치하는 후보만 남깁니다.
- Python에서 기존 KURE 방식을 비교할 때는 `NoteSearch(rerank=True, independent=False)`를 사용합니다. STEP 15-8과 15-9의 비교 스크립트는 각 시점의 방식을 유지합니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_10_practice/benchmark.py
```

이 명령은 같은 저장본의 STEP 15-9 평가 결과와 비공개 기준 자료가 필요합니다. 예열 후 두 방식을 3회씩 교차 측정하며 기존 순위와 원본 연결을 확인합니다. 결과는 `data/evaluation/practice_comparison.md`와 JSON에 저장합니다.

기존 10문항을 사용해 검색용 설명을 조정하고 다시 평가한 결과는 필기 7/10→7/10, 실습 3/4→4/4, 평균 659.2→905.6ms입니다. 처음 보는 질문의 성능은 따로 평가해야 합니다.

## STEP 15-11 새 실습 질문 평가

기존 검색 규칙을 고정하고, 필기에 구현 근거가 있는 별도 실습 문항 10개로 단원 방식과 독립 방식을 비교합니다. 문항과 근거 그룹을 먼저 정해 둔 비공개 파일 `data/evaluation/unseen_targets.json`과 해당 저장본이 필요합니다.

```powershell
.\.venv\Scripts\python.exe task/step_15_11_evaluation/benchmark.py
```

예열 후 방식별로 문항마다 3회씩 교차 측정합니다. 필기와 실습은 각각 상위 3건 안에 필요한 근거가 모두 있는지 확인합니다. 통합 지표는 향후 LLM에 전달할 두 결과의 합집합에서 코드 기준을 충족하는지 확인합니다. 측정 결과는 `data/evaluation/unseen_comparison.md`와 JSON에 저장합니다.

이번 평가 결과는 필기 9/10→9/10, 실습 9/10→9/10, 통합 근거의 코드 충족 9/10→9/10, 평균 610.2→796.9ms입니다. 초기 준비 시간과 답변 생성은 제외했습니다. 기존 문항과 평가 대상이 다르므로 같은 실습 문항에서 두 방식을 비교하세요. 실습 1위만 보면 9/10에서 8/10으로 바뀌었습니다.

## STEP 15-12 복합 질문 검색

독립 실습 검색과 KURE를 함께 사용하는 통합 모드와 실습 모드에서 질문 분해가 기본으로 동작합니다. 한국어 연결 표현을 보고 최대 세 작업으로 나누고 앞부분의 주제어를 이어받습니다. 단순 질문은 기존 검색을 유지합니다. 한국어 어미와 명사를 잘못 구분하거나 명시적 연결어가 없는 작업을 놓칠 수 있습니다.

- 원래 질문의 필기 검색 결과를 유지합니다. 실습 코드에서 작업별로 구별되는 단서를 확인합니다. 등록된 한글 용어는 코드 블록의 영문 호출 패턴과 대조합니다. 다른 작업은 공통 토큰을 제외한 뒤 코드 본문과 겹치는 토큰 중 IDF가 3.5 이상이거나, 2 이상인 값의 합이 5 이상이면 해당 결과를 우선 사용합니다. 이 수치는 검색을 줄이기 위한 실험값이며 실제 구현을 보장하지 않습니다.
- 단서가 부족한 작업만 BM25와 벡터 검색을 수행합니다. 작업당 코드 후보 최대 10건을 재정렬합니다. 모든 작업에서 단서를 찾은 경우 기존 순서를 유지합니다.
- 추가 결과는 KURE 점수가 0 이상일 때만 채택합니다. 등록한 호출 패턴이 있으면 일치하는 후보를 우선합니다. 작업별 1위에 우선 자리를 배정하고 남는 자리는 원래 질문의 결과부터 채웁니다. 최종 상한은 필기 3건과 코드 3건입니다. 통합 시 같은 ID는 한 번만 포함합니다.
- `--no-decompose` 또는 `NoteSearch(rerank=True, decompose=False)`로 이전 검색을 재현합니다. 통합 결과의 `subqueries`에서 분해 내용을, `extra_queries`에서 실제 추가 검색을 확인합니다. 재정렬을 끄거나 단원 방식 또는 이전 Markdown을 사용할 때는 분해하지 않습니다.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py
.\.venv\Scripts\python.exe task/step_15_12_decomposition/benchmark.py
```

두 번째 명령은 비공개 평가 폴더 `data/evaluation/`의 `unseen_targets.json`, `unseen_comparison.json`, `compound_targets.json`과 같은 저장본이 필요합니다. STEP 15-11 실습 10문항과 새 복합 실습 10문항을 따로 집계하며 방식별 3회씩 교차 측정합니다. 결과는 같은 폴더의 `decomposition_comparison.md`와 JSON에 저장합니다.

필기와 실습 코드를 합친 결과가 필요한 구현을 모두 포함하면 성공입니다. 각 근거 그룹에서 한 개 이상 찾아야 하며 한 조각으로 여러 그룹을 충족할 수도 있습니다. 첫 실험에서 모든 작업을 재검색하자 기존 근거 일부가 밀렸습니다. 이를 보고 추가 검색 기준과 용어 대응을 조정한 뒤 같은 문항으로 다시 검증했습니다. 기존 실습은 전부 충족 9/10→10/10, 코드 근거 10/11→11/11, 평균 841.6→930.9ms입니다. 새 복합 실습은 전부 충족 9/10→10/10, 코드 근거 22/23→23/23, 평균 836.3→898.6ms입니다. 준비와 예열, LLM 답변 생성은 제외했습니다. 새 질문에 대한 성능은 별도 검증이 필요합니다.

## STEP 15-13 질문 유형과 근거 판정

KURE와 독립 실습 검색을 쓰는 기본 통합 모드에서 동작합니다. 이전 통합 결과는 `--no-filter` 또는 `NoteSearch(rerank=True, relevance=False)`로 확인합니다. 개별 검색 모드는 순위를 직접 확인할 수 있도록 유지했습니다.

- 개념 질문에는 실습 검색을 생략합니다. 반환할 필기 본문에서 코드 블록을 제거하며 `has_code`는 원본 기준입니다. 원본 파일과 벡터는 바뀌지 않습니다.
- 구현 요청은 필기와 코드를 함께 찾습니다. 복합 요청은 작업별 구현 단서를 점검합니다. 검색 전에 저장된 영문 표현과 대조해 미등록 기술명으로 판단한 작업은 보류합니다. 전부 보류하면 모델을 호출하지 않습니다.
- 별도 질문 20개에서 관련 질문의 최저 1위 로짓은 2.301, 무관한 질문의 최고 1위 로짓은 0.932였습니다. 중간값을 반올림해 1.6을 택했습니다. 통합 후보 최고점이 이 값보다 낮으면 근거를 반환하지 않습니다. 통과해도 음수인 필기와 코드는 제외합니다.
- `intent`는 개념·구현·복합 구현, `support`는 `sufficient`(충분 추정), `partial`(일부), `none`(미발견)입니다. `missing`에 근거가 부족한 요청, `unknown_terms`에 확인되지 않은 표현을 담습니다. `top_score`는 최고 로짓이며 검색 생략 시에는 값이 없습니다.
- 이 판정은 저장된 자료에 대한 추정입니다. 새로운 영문 변수명, 한글 표기 차이나 복잡한 문장에서는 잘못 판단할 수 있습니다. 모델 또는 필기 범위가 바뀌면 기준을 재검증하세요.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py
.\.venv\Scripts\python.exe task/step_15_13_relevance/benchmark.py
```

비공개 자료 없이 판정 규칙만 확인하려면 프로젝트 루트에서 `.\.venv\Scripts\python.exe -m unittest task.step_15_13_relevance.test_relevance`를 실행합니다.

비교에는 동일한 저장본, `data/evaluation/`에 있는 `decomposition_comparison.json`과 실습·복합·개념·범위 밖의 비공개 문항 파일 4개가 필요합니다. 예열 후 각 문항을 방식별로 3회 교차 실행합니다. `relevance_comparison.md`와 JSON에 결과를 저장합니다.

유형별 10문항을 평가했습니다. 실습은 필요한 구현 근거를 모두 찾으면, 개념은 목표 필기를 찾고 실습 결과와 코드 블록을 생략하면, 범위 밖은 아무 근거도 반환하지 않으면 성공입니다. 측정 결과는 실습 10→10개, 복합 10→10개, 개념 5→10개, 범위 밖 0→10개, 전체 평균 884.2→622.6ms입니다. 범위 밖에서 8문항은 검색 전 종료했습니다. 같은 조각이 여러 요구사항을 충족할 때 판정 정보가 누락되는 문제를 첫 측정에서 찾아 수정했습니다. 같은 문항으로 다시 측정했으며 검색 순위는 그대로입니다. 전체 평균은 질문 유형의 구성에 따라 달라집니다. 모델 초기 준비와 답변 생성은 제외했습니다.

## STEP 15-14 학습 범위가 섞인 질문

KURE와 독립 실습 검색을 사용하는 통합 모드에 적용합니다. 이전 동작은 `--no-mixed-scope` 또는 `NoteSearch(rerank=True, mixed_scope=False)`로 재현합니다. `--no-filter`를 지정하면 STEP 15-13과 15-14의 판정을 모두 끕니다.

- 변수나 객체의 이름으로 명시한 영문 표현은 검색할 때 일반화합니다. 원래 질문과 `identifiers`에 사용자가 붙인 이름을 남깁니다.
- 확인 가능한 부분은 `retrieval_query`로 검색하고 나머지는 `missing`과 `unknown_terms`에 표시합니다. 필기에 있는 라이브러리도 호출 경로를 대조합니다. 병렬로 나열한 대상과 일부 한글 비교 표현도 구분합니다.
- 일부 기술을 제외한 뒤 코드 근거를 찾을 때는 기존 용어표와 저장된 코드의 호출 표기를 활용합니다. 이전 관련도 기준 1.6을 유지합니다.
- 판정은 저장된 필기의 표현에 의존합니다. 별칭, 복잡한 비교문, 역할이 불분명한 이름은 잘못 처리할 수 있습니다. 사용자의 실제 학습 이력이나 코드 실행 여부를 증명하지 않습니다.

```powershell
.\.venv\Scripts\python.exe task/step_14_15_search/search_notes.py
.\.venv\Scripts\python.exe -m unittest task.step_15_13_relevance.test_relevance task.step_15_14_scope.test_scope
.\.venv\Scripts\python.exe task/step_15_14_scope/benchmark.py
```

두 번째 명령은 비공개 필기 없이 규칙을 점검합니다. 마지막 명령은 같은 저장본과 비공개 평가 자료가 필요합니다. `data/evaluation/` 안의 기존 4개 문항 파일과 `mixed_targets.json`, `decomposition_comparison.json`, `relevance_comparison.json`을 확인한 뒤 `mixed_comparison.md`와 JSON을 생성합니다.

신규 20문항 중 15문항은 필요한 근거를 확보하고 미등록 부분만 구분해야 합니다. 나머지 5문항은 새 변수명 때문에 학습 근거를 제외하는지 검사합니다. 문항별로 각 방식을 3회씩 교차 측정했습니다. 기존 40/40→40/40, 평균 709.6→709.7ms. 신규 5/20→20/20, 평균 385.1→818.9ms. 전체 45/60→60/60, 평균 601.4→746.1ms.

최초 360회 중 한 번이 607.298초로 기록되어 원인을 특정하지 못했습니다. 최초 전체 평균은 600.5→4115.6ms였습니다. 위 평균은 해당 문항만 두 방식 모두 다시 3회씩 측정해 반영했습니다. 원래 결과도 로컬에 보관합니다.

새 문항으로 처음 확인한 문제를 보완한 뒤 같은 문항으로 다시 측정했습니다. 반환을 생략하던 질문에서 검색을 수행하면 시간이 더 걸릴 수 있습니다. 준비와 예열, 화면 출력, LLM 답변 생성은 제외했습니다.

## 로컬 평가

`.\.venv\Scripts\python.exe task/step_14_15_search/compare_search.py`로 이전 자료와 현재 저장본을 비교합니다. 기존 평가 자료와 검토한 근거 대응표 `data/evaluation/notion_targets.json`이 필요합니다. 질문 번호 유무를 구분하고 필기와 구현 코드를 각각 채점합니다. 결과는 같은 폴더의 `notion_comparison.md`와 JSON에 저장됩니다. 근거가 변경되면 대응표를 다시 검토하세요.

이전 컬렉션만 평가할 때는 아래 명령을 사용합니다.

비공개 평가 자료가 있는 PC에서 `.\.venv\Scripts\python.exe task/step_14_15_search/evaluate_search.py`를 실행합니다. 문항과 근거 ID가 담긴 `data/evaluation/step14_1.json`은 공개 저장소에서 제외합니다. 이 파일이 없어도 검색은 가능합니다.

평가표의 숫자는 문항별로 필요한 근거를 모두 찾기까지의 최소 검색 건수입니다. 각 그룹에서 하나 이상의 근거가 필요하며, 3 이하이면 상위 3건으로 충족합니다. 설명과 실제 구현 코드의 기준은 별도로 관리합니다. 이 평가는 검색 결과에 필요한 필기가 있는지 측정합니다.

## 공개 범위

현재 Git은 허용 목록에 있는 코드와 README, AGENTS, PROGRESS, CHANGELOG, requirements.txt, .gitignore만 추적하도록 설정했습니다. 새 소스 파일을 추가할 때는 `.gitignore`에 공개할 파일을 명시하고 `git diff --cached --name-only`로 커밋 대상을 확인하세요. 원본과 가공 데이터, 이미지, 인증 정보 및 로컬 DB는 비공개로 보관하세요.
