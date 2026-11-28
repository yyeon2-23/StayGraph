# StayGraph · LOTTE AX CHALLENGE 2026

롯데 계열사에 흩어진 고객 신호(호텔·멤버스·쇼핑·테마파크)를 하나의 온톨로지로 연결해, 여행 조건에 맞는 호텔 객실·패키지를 추천하고 **추천 근거를 원문 그대로 보여 주는** 개인화 추천 서비스 프로토타입입니다. 롯데호텔 과제 5를 위해 만들었습니다.

<p align="center">
  <img src="artifacts/customer-hero-preview.png" alt="StayGraph 고객 첫 화면" width="900">
</p>

| 항목 | 내용 |
|---|---|
| 공모전 | LOTTE AX CHALLENGE 2026 · 롯데호텔 과제 5 |
| 공모전 일정 | 예선 접수 2026.10.28 ~ 11.04 · 본선 2026.11.24 ~ 11.25 |
| 형태 | 로컬에서 실행하는 웹 프로토타입 (고객 화면 + 관리자 화면), Windows 실행 파일 |
| 사용 기술 | Python, FastAPI, Pydantic, PyTorch(학습)·NumPy(실행 파일 추론), SQLite, Vanilla JS·SVG, Ollama(선택), PyInstaller |
| 데이터 | 전부 합성 데이터 (7개 호텔, 객실 14개·패키지 14개, 고객 시나리오 5개) |

**고객·가격·재고·시설·반려동물 정책·상품명·학습 레이블은 모두 합성 데이터입니다.** 호텔 이름만 사례 구분용으로 사용하며 실제 판매 상품이나 정책을 나타내지 않습니다. 실제 예약과 결제는 실행하지 않습니다.

## 화면 미리보기

| 추천 근거 살펴보기 (GraphRAG) | 관리자 · 온톨로지 편집기 |
|---|---|
| <img src="artifacts/graphrag-customer.png" alt="추천 근거 살펴보기" width="440"> | <img src="artifacts/admin-ontology-release.png" alt="온톨로지 편집기" width="440"> |
| 추천 상품을 시작점으로 조건·정책·근거 문장을 찾아 인용합니다. | 출처 블록과 선호 블록을 끌어 놓고 연결해 추천 규칙을 바꿉니다. |

| 관리자 · 추천 미리보기 | 관리자 · 모델 평가 |
|---|---|
| <img src="artifacts/admin-recommend-release.png" alt="추천 미리보기" width="440"> | <img src="artifacts/admin-evaluation-release.png" alt="모델 평가" width="440"> |
| 5개 고객 시나리오의 추천 결과, 제외 사유, 활성 관계 그래프 | 출처 조건별 NDCG@3·Recall@3 비교 |

<details>
<summary><strong>모바일·태블릿 화면 펼치기</strong></summary>

| 고객 모바일 | 추천 근거 모바일 | 관리자 모바일 | 태블릿 |
|---|---|---|---|
| <img src="artifacts/customer-mobile-preview.png" alt="고객 모바일" width="190"> | <img src="artifacts/graphrag-mobile.png" alt="추천 근거 모바일" width="190"> | <img src="artifacts/admin-mobile-release.png" alt="관리자 모바일" width="190"> | <img src="artifacts/customer-tablet-preview.png" alt="태블릿" width="260"> |

</details>

## 동작 구조

```mermaid
flowchart LR
    S["계열사 원천 데이터<br/>호텔 · 멤버스 · 쇼핑 · 테마파크"] --> P["표준화 · 동의 검증<br/>중복 · 시각 · 보유기간"]
    P --> O["온톨로지<br/>관측 행동 → 10개 선호 특성"]
    O --> F["필수조건 필터<br/>지역 · 날짜 · 정원 · 예산 · 재고 · 반려동물"]
    F --> R["하이브리드 랭킹<br/>0.65 × sigmoid(GNN) + 0.35 × 콘텐츠"]
    R --> C["고객 추천 화면"]
    R --> G["GraphRAG 근거 설명<br/>상품 → 조건·정책 → 근거 문장"]
    A["관리자 온톨로지 편집기"] -. 검증 후 저장 .-> O
```

- 필수조건 필터는 모델보다 먼저 적용되고, 랭킹이 필터 결과를 뒤집지 못합니다.
- 출처가 없는 고객은 그 출처를 부정 신호로 쓰지 않고 마스킹합니다. 모델이 없거나 온톨로지가 바뀌었거나 이력이 부족하면 콘텐츠 기반 추천으로 전환합니다.
- GraphRAG의 로컬 LLM은 허용된 근거 ID를 고르기만 하고, 답변 문장은 서버가 원문에서 인용합니다. 그래서 요금·정책·순위를 지어낼 수 없습니다.

## 검증 결과

| 항목 | 결과 |
|---|---|
| 자동 테스트 | 50개 통과 ([`graphrag-unit-tests.txt`](artifacts/graphrag-unit-tests.txt)) |
| 브라우저 검사 | 31개 항목 통과 ([`browser-check.json`](artifacts/browser-check.json)) |
| 추천 불변성 | 가족·출장·기념일·신규·반려동물 5개 시나리오에서 GraphRAG 적용 전후 순위·점수·조건 결과가 같음 |
| 합성 평가 · 전체 출처 | NDCG@3 0.560 → **0.608**, Recall@3 0.690 → **0.736** (콘텐츠 → GNN + 콘텐츠) |
| 합성 평가 · 호텔만 | NDCG@3 0.385 → 0.410, Recall@3 0.516 → 0.540 |

합성 평가는 학습 1,800건과 독립 평가 500건, 고정 시드 42로 측정했습니다([`evaluation.json`](artifacts/evaluation.json)). 합성 데이터의 규칙에 대한 적합도이며 실제 예약 전환이나 고객 만족 향상을 뜻하지 않습니다. 성능 차이는 하이브리드 모델에서 나온 것이고 GraphRAG 때문이 아닙니다.

## 바로 실행

### Windows 실행 파일

실행 파일(`StayGraph.exe`, 약 46MB)은 저장소에 포함하지 않았습니다. 아래 "다시 만들려면"의 `./build-exe.ps1`로 빌드합니다. 실행 파일을 더블클릭하면 실행 관리자 창이 뜨고 고객 페이지가 자동으로 열립니다. 관리자 페이지 버튼과 종료 버튼을 제공합니다. Python을 설치할 필요가 없으며 사진·글꼴·데이터·학습 모델을 함께 포함합니다.

온톨로지 편집 및 관심 저장은 실행 파일 옆 `사용자데이터/staygraph.sqlite3`에 유지됩니다. 기존 개발 서버가 사용하는 `runtime/demo.sqlite3`와 별개입니다. 로컬 주소가 사용 중이면 다른 포트를 자동으로 선택하고, 중복 실행 시 기존 고객 페이지를 엽니다.

실행 파일에서는 학습된 `ranker.pt`의 가중치를 `ranker.npz`로 변환하고 동일한 관계별 메시지·어텐션·점수를 NumPy로 계산합니다. 콘텐츠 기반으로 강등하지 않고 학습된 추천을 유지합니다. 학습 자체는 Python 개발 환경에서 수행합니다. 원본 PyTorch와의 수치 비교 결과는 `artifacts/portable-model-check.json`, 실제 EXE의 검증 결과는 `artifacts/exe-self-test.json`에 기록합니다.

다시 만들려면 개발 환경에 PyInstaller를 설치하고 이 폴더에서 `./build-exe.ps1`을 실행하세요. 학습 가중치 변환 → 수치 검증 → 기본 테스트 → 실행 파일 생성 → EXE 자체 검증을 수행합니다. 결과는 같은 폴더의 `StayGraph.exe`입니다.

### Python 개발 환경

필요한 패키지와 CPU PyTorch가 설치된 Python 환경이라면 이 폴더에서 다음을 실행합니다.

```powershell
python run.py
```

- 고객 페이지: <http://127.0.0.1:8765>
- 관리자 페이지: <http://127.0.0.1:8765/admin>
- API 명세/실행: <http://127.0.0.1:8765/docs>
- 종료: 실행한 터미널에서 `Ctrl+C`
- 다른 포트: `python run.py --port 8766`

다른 컴퓨터에서는 Python 3.11 이상을 설치하고 다음을 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

`start.ps1`도 가상환경 생성·기본 패키지 설치·서버 시작을 수행합니다. 기본 설치만으로 콘텐츠 기반 추천이 작동합니다. 학습 모델까지 사용하려면 같은 Python 환경에서 추가로 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m lotte_ax.training --epochs 80
.\.venv\Scripts\python.exe run.py
```

모델 학습 후에는 서버를 재시작하세요. 모델이나 PyTorch가 없으면 관리자 미리보기에 이유를 표시하고 콘텐츠 기반 추천을 사용합니다. API 키, 클라우드 계정, GPU는 필요하지 않습니다. Pretendard 글꼴과 사진은 프로젝트에 포함되어 있어 외부 연결 없이 표시됩니다.

## 설치 없이 체험하는 HTML 버전

외부 서버 없이 브라우저에서 바로 열리는 단일 HTML 체험판을 만들 수 있습니다. 작성자 노션의 [09. StayGraph 실행 테스트](https://app.notion.com/p/40c959378b2281169c5dd1f34ec6b52e)에 첨부해 사용했습니다(비공개 페이지일 수 있습니다).

| 고객 체험 | 관리자 체험 |
|---|---|
| <img src="artifacts/notion-customer-preview.png" alt="HTML 체험판 고객 화면" width="440"> | <img src="artifacts/notion-admin-preview.png" alt="HTML 체험판 관리자 화면" width="440"> |

- 고객 추천·검색·관심 저장과 관리자 블록·관계 드래그 편집을 한 파일에서 전환합니다.
- 검증·저장한 관계는 이 체험 화면의 다음 추천부터 반영됩니다. 새로고침 시 초기화되며 로컬 SQLite 데이터와는 연결되지 않습니다.
- 콘텐츠 기반 추천을 실행하며 PyTorch GNN은 실행하지 않습니다. 5가지 시나리오에서 기존 콘텐츠 엔진의 순위·요금·점수와 비교 검증했습니다.
- HTML 내부에 사진·글꼴·합성 데이터가 포함되어 외부 요청 없이 작동합니다. 제한된 실행 환경에 맞춰 버튼 검색과 포인터 기반 블록 드래그를 적용했습니다.
- 생성 위치: `dist/StayGraph-Notion-Test.html` (저장소에는 포함하지 않음). 브라우저에서 직접 열 수도 있습니다.
- 재생성: `python scripts/build_notion_demo.py` (개발 도구 `fonttools`, `brotli` 필요). 결과 파일을 노션 HTML 첨부로 올린 뒤 embed 블록에 배치합니다.
- 재검증: 로컬 개발 서버를 실행한 상태에서 `python scripts/check_notion_demo.py`. 임시 데이터베이스와 별도 브라우저 프레임을 사용합니다.
- 검증 기록: `artifacts/notion-browser-check.json` 및 `notion-customer-preview.png`, `notion-admin-preview.png`.

## 화면에서 할 수 있는 일

1. **고객 페이지**: 여행 조건을 입력하고 추천 객실·가격·이유를 확인합니다. 반려동물 동반 확인과 관심 저장을 지원합니다. 개발용 지표·원천 선택·모델 선택·온톨로지 편집은 표시하지 않습니다.
2. **관리자 / 온톨로지 관리**: 블록을 끌어 추가하고, 연결점 사이를 드래그해 관계를 생성합니다. 오른쪽 속성 패널에서 이름·출처·추천 속성·관측 항목·강도·활성 여부를 수정합니다. 코드나 JSON을 입력할 필요 없이 편집할 수 있습니다.
3. **관리자 / 추천 미리보기**: 5개 고객 시나리오, 출처 선택, 추천 모델 비교, 활성 관계 그래프, 제외 사유와 JSON 다운로드를 제공합니다.
4. **관리자 / 데이터 통합**: 계열사별 원천 JSON을 공통 이벤트 형식으로 변환·검증합니다. 미리보기는 저장되지 않습니다.
5. **관리자 / 모델 평가**: 전체/호텔만/멤버스만/이력 없음 조건별 NDCG@3·Recall@3를 비교합니다. 현재 온톨로지와 평가 당시 구조가 다르면 알려줍니다.

### GUI 온톨로지 편집 방법

1. `/admin`에서 **데이터 출처** 또는 **추천 선호** 블록을 캔버스로 끌어 놓습니다. 버튼을 눌러 추가하는 방식도 지원합니다.
2. 블록을 선택해 오른쪽 패널에서 이름과 연결할 실제 출처/추천 속성을 지정합니다. 예를 들어 `산책과 휴식`이라는 선호 블록을 기존 `휴식·웰니스` 속성에 연결할 수 있습니다.
3. 출처 블록 **오른쪽 점 → 선호 블록 왼쪽 점**으로 끌어 관계를 만듭니다. 점을 차례로 클릭하거나 **관계 추가** 버튼으로 시작·도착을 선택할 수도 있습니다.
4. 관계를 선택해 관측 항목과 강도를 수정합니다. 새 관측 항목 코드는 선택적으로 직접 입력할 수 있지만, 실제 원천에 그 항목이 관측되어야 추천에 기여합니다.
5. 블록/관계를 선택한 뒤 **삭제** 또는 `Delete`를 누릅니다. 블록 삭제 시 연결 관계도 함께 삭제됩니다. `Ctrl+Z`/되돌리기, `Ctrl+Shift+Z`/다시 실행을 지원합니다.
6. **변경 검증 → 저장·적용**으로 반영합니다. 저장 전 편집은 고객에게 영향을 주지 않습니다. 저장 후 다음 추천 요청부터 새 관계가 사용됩니다. 배치·표시명·관계·버전이 SQLite에 저장되어 새로고침 후 복원됩니다.

빈 공간 드래그로 화면 이동, 휠/버튼으로 확대·축소, 전체 보기와 자동 정렬을 지원합니다. 이름·위치만 변경하면 학습 모델을 그대로 사용합니다. 관계 변경은 기본 추천으로 즉시 반영하고, 해당 구조의 GNN은 재학습 후 사용할 수 있습니다. 관계를 전부 제거해도 현재 여행 조건 기반 추천은 유지합니다.

현재 두 페이지는 **URL·화면·작업 흐름 분리**이며 관리자 로그인/역할별 접근 통제는 포함되지 않은 로컬 데모입니다.

## 구현 범위와 구조

| 모듈 | 구현 |
|---|---|
| `lotte_ax/data.py` | 7개 호텔 사례, 객실 14개 + 패키지 14개, 5개 고객, 4개 원천 형식의 합성 샘플 생성 |
| `lotte_ax/pipeline.py` | 검증된 식별자 연결, 개인화 동의 확인, 스키마 표준화, 중복 제거, 시각·보유기간 검증, 최신성 가중치, 고객별 가용 관계 집계 |
| `lotte_ax/constraints.py` | 지역·정원·판매기간·투숙기간·숙박일 수·모든 숙박일의 재고·1박 예산·반려동물 무게/마릿수/요금 검사 |
| `lotte_ax/model.py` | PyTorch 관계별 메시지 변환, 마스킹된 관계 어텐션 집계, 고객/상품 임베딩 점수 |
| `lotte_ax/training.py` | 재현 가능한 합성 학습, 출처 dropout, 독립 합성 고객 평가, 모델·지표 저장 |
| `lotte_ax/engine.py` | 필터와 랭킹 분리, 모델 호환성 확인, 신규 고객 fallback, 추천 근거·그래프 생성 |
| `lotte_ax/store.py` | SQLite 온톨로지 버전·변경 이력·추천 노출·피드백 저장, 버전 충돌 검출 |
| `lotte_ax/graph_editor.py` | 기존 온톨로지의 편집 그래프 변환 및 GUI 관계를 실행 가능한 추천 규칙으로 변환 |
| `lotte_ax/local_review.py` | 선택적 로컬 Ollama 의미 검토. 제안은 자동 적용하지 않음 |
| `lotte_ax/api.py` | FastAPI API와 로컬 데모 제공 |
| `web/` | 별도 빌드가 필요 없는 한국어 화면, 반응형 레이아웃, SVG 그래프 |
| `web/customer.js`, `web/index.html` | 고객용 추천 화면 |
| `web/graph-editor.js`, `web/admin.html` | 관리자 그래프 편집기, 드래그·연결·삭제·속성 수정·실행 취소 |
| `tests/test_system.py` | 추천 제약·결측·권한·데이터 품질·모델 마스킹·API 검증 |
| `tests/test_graph_editor.py` | 그래프 저장·규칙 반영·레이아웃 보존·버전 충돌·잘못된 연결 검증 |
| `data/` | 직접 수정 가능한 합성 원천·동의·식별자·상품·온톨로지 JSON |
| `artifacts/` | 학습 가중치, 평가 결과, 화면 미리보기 |

### 추천 로직

- 사용자가 이번 여행에 명시한 조건과 호텔/멤버스/쇼핑/테마파크의 관측 신호를 분리합니다.
- 이벤트 → 의미 특성 → 출처별 프로파일은 검증된 온톨로지 규칙으로 생성합니다. 출처별 프로파일 → 고객 표현은 관계별 선형 변환과 마스킹된 어텐션으로 학습합니다. 일반적인 임의 그래프 전체를 학습하는 PyG R-GCN 구현이 아니라 이 구조에 맞춘 작은 관계형 GNN입니다.
- 없는 출처는 집계 분모와 어텐션에서 제외합니다. 모든 출처가 없어도 현재 조건과 상품 특성으로 추천합니다. 익명 집계 prior는 선택 사항이며 개인의 구매내역으로 표시하지 않습니다.
- 콘텐츠 점수는 특성 적합도 90% + 합성 인기 10%입니다. 혼합 점수는 학습 점수의 sigmoid 변환 65% + 콘텐츠 35%입니다. 이 혼합 비율은 설계값이며 학습된 가중치라고 주장하지 않습니다. 점수는 예약 확률이 아닙니다.
- 상품 필수조건은 모델보다 먼저 적용합니다. 해당하는 상품이 없으면 빈 결과와 제외 사유를 반환하며 조건을 자동 완화하지 않습니다.
- 반려동물 용품 구매는 관심 신호입니다. 동반 여부는 질문으로 확인하고, 동반 시 무게와 마릿수까지 있어야 해당 상품을 통과시킵니다. 동반하지 않는다고 답하면 이번 추천의 반려동물 신호를 제외합니다.
- 추천 경로는 실제 입력과 상품 특성의 연결을 보여줍니다. 모델의 인과적 기여도·어텐션 중요도 설명으로 해석하지 않습니다.

### 데이터 교체 및 확장

`data/`의 예시는 최초 실행 시 생성되며 파일이 있으면 덮어쓰지 않습니다. 원천을 바꿀 때는 다음을 함께 맞춥니다.

1. `source_events.json`: 출처별 레코드. 필드 매핑 실행 규칙은 `pipeline.py`가 참조하는 `data.py`의 `FIELD_MAPS`입니다. `field_maps.json`은 설명용 내보내기입니다.
2. `identity_links.json`: 출처 ID와 가명 고객키의 확인된 연결. 이름·이메일 유사도에 의한 추측 매칭은 없습니다.
3. `consents.json`: 고객·출처·목적별 허용, 시작/만료, 철회 시각. 접근 권한이 없는 출처는 사용하지 않습니다.
4. `catalog.json`: 객실/패키지 마스터와 일별 재고·가격. 날짜별 재고가 없으면 샘플의 `default_inventory`를 쓰므로, 운영 시스템에서는 실시간 재고 어댑터로 대체해야 합니다.
5. `ontology.json`: 첫 SQLite 생성에 쓰는 초기값입니다. 실행 후에는 화면/API에서 관리한 SQLite의 최신 온톨로지가 기준입니다.

현재 게스트는 객실 1개를 기준으로 계산하며 어린이도 정원에 포함합니다. 복수 객실 배정, 연령별 요금, 객실/패키지 간 재고 차감, 예약 트랜잭션은 포함되지 않습니다. 샘플의 기본 투숙기간은 2026~2027년이며 그 이후에는 상품 기간과 시나리오를 갱신해야 합니다.

GUI 블록은 최대 80개, 관계는 최대 100개이며 자유롭게 추가·삭제할 수 있습니다. 각 블록은 현재 지원하는 데이터 출처 4개 또는 추천 속성 10개 중 하나에 연결됩니다. 여러 표시용 블록을 같은 속성에 연결할 수 있지만 동일한 `출처·관측 항목·추천 속성` 규칙의 중복은 거부합니다. 연결 없는 블록은 추천에 영향을 주지 않습니다. 관계 방향은 `Source → Preference`이며 잘못된 방향·없는 블록·중복 ID는 저장되지 않습니다.

새 원천 어댑터나 새로운 모델 차원을 추가하려면 `schema.py`, 메시지 전달, 샘플 생성, 학습 코드를 함께 확장해야 합니다. 구조 변경 시 해시가 다른 모델은 사용하지 않습니다. 최신 온톨로지로 다시 학습하고 서버를 재시작합니다. GUI 배치는 모델 호환성 해시에서 제외합니다.

### 선택적 로컬 언어모델

이미 Ollama와 모델이 설치되어 있다면 다음처럼 모델 이름을 설정한 뒤 서버를 실행합니다. API 주소는 `127.0.0.1:11434`로 고정했습니다.

```powershell
$env:AX_OLLAMA_MODEL = '설치된-모델-이름'
python run.py
```

온톨로지 검증 화면에서 의미 일관성 검토를 요청합니다. 연결되지 않아도 결정적 검증은 동작합니다. 이번 검증에서는 로컬 언어모델이 설정되지 않아 실제 모델 응답은 확인하지 않았습니다. 신규 원천 스키마의 LLM 자동 매핑은 포함되지 않으며 실제 변환은 코드에 정의한 규칙만 사용합니다.

## 테스트 및 모델 학습

```powershell
python -m unittest discover -s tests -v
python -m lotte_ax.training --epochs 80 --samples 1800
```

`python scripts/check_browser.py`로 브라우저 검증을 재현할 수 있습니다. Playwright Python 패키지와 Microsoft Edge가 필요합니다. 이 스크립트는 임시 데이터베이스와 별도 로컬 서버를 생성하므로 사용자의 편집 내용은 변경하지 않습니다. 고객 5종, 블록 드래그 추가·이동, 연결점 드래그, 속성 수정, 저장·새로고침, 삭제·되돌리기, 데이터 변환, 모델 평가, 다운로드, 모바일 레이아웃을 확인합니다. 결과와 화면은 `artifacts/`에 저장합니다.

학습 결과는 `artifacts/ranker.pt`, 평가 결과는 `artifacts/evaluation.json`에 저장합니다. 현재 SQLite 온톨로지를 반영하며 데이터 시드 42를 사용합니다. 학습과 평가는 서로 다른 합성 고객 집합입니다. 실제 시간순 로그를 분리한 검증은 아니며, 실제 로그 확보 후 요청 시점 이전의 정보만 사용하는 평가를 추가해야 합니다. 합성 평가 지표로 실제 사업 효과를 주장할 수 없습니다.

PyTorch 없이도 기본 기능 테스트는 작동하며, 모델 수학 검증 1개만 건너뜁니다. 실제 운영용 인증·권한 관리·암호화·동의 수집 시스템·개인정보 삭제 절차·외부 DB 연결·NPU 최적화는 후속 연동 범위입니다. 현재 서버는 로컬 주소에만 바인딩됩니다.

## API 예제

```powershell
$sampleRequest = (Get-Content -LiteralPath data/scenarios.json -Raw -Encoding UTF8 | ConvertFrom-Json)[0].request
$requestBody = $sampleRequest | ConvertTo-Json -Depth 10
Invoke-RestMethod -Uri http://127.0.0.1:8765/api/recommend -Method Post -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($requestBody))
```

| 경로 | 기능 |
|---|---|
| `GET /api/scenarios` | 합성 고객 시나리오 |
| `POST /api/recommend` | 필터·추천·근거·그래프 |
| `GET /api/catalog` | 합성 상품 카탈로그 |
| `POST /api/ingest/preview` | 원천 레코드 변환 검증, 저장 안 함 |
| `GET /api/ontology` | 최신 온톨로지와 변경 이력 |
| `POST /api/ontology/validate` | 타입·중복·범위·선택적 의미 검토 |
| `PUT /api/ontology` | 기대 버전 확인 후 변경 적용 |
| `GET /api/admin/graph` | 편집 그래프·속성 선택지·변경 이력 |
| `POST /api/admin/graph/validate` | GUI 그래프의 타입·중복·연결·버전 검증 |
| `PUT /api/admin/graph` | 그래프 배치 저장 및 추천 규칙 반영 |
| `POST /api/feedback` | 표시된 추천 상품의 반응 저장 |
| `GET /api/evaluation` | 저장된 합성 평가 결과 |

## 원본 명세 및 구현 참고

### 호텔 디자인 적용

고객 화면은 사용자가 제공한 더그랜드롯데 서울 스크린샷과 저장한 `얼리버드 30일 전` HTML·리소스 ZIP을 참고했습니다. 전체 화면 객실 사진, 투명한 2단 헤더, 오른쪽의 짙은 검색 패널, `#816c5b` 색상, 사각형 버튼, 여백이 넓은 추천 카드로 구성했습니다. 서비스 이름과 내용은 StayGraph를 유지하며 공식 예약 기능은 제공하지 않습니다.

- 고객: `web/index.html`, `web/customer.css`, `web/customer.js`
- 공통 글꼴·색상: `web/hotel-base.css`
- 관리자 색상 적용: `web/admin-theme.css` (기존 온톨로지 편집 기능과 레이아웃 유지)
- 사진과 Pretendard Variable 글꼴: `web/assets/lotte/`. 외부 네트워크 없이 로컬에서 제공합니다. 세부 출처는 해당 폴더의 `SOURCES.md`를 참고하세요.
- 사진 슬라이드의 이전·다음·재생·정지, 여행 목적 바로 선택, 체크아웃 날짜 검증, 검색 후 추천 결과로 이동을 지원합니다. 슬라이드는 처음에는 정지 상태이며 재생 버튼으로 시작합니다.
- 사진은 디자인 참고용입니다. 합성 추천 상품의 실제 객실 사진이나 실제 제공 시설을 뜻하지 않습니다. 원본 사이트의 스크립트·분석 추적·로그인·결제 코드는 포함하지 않았습니다.

브라우저 검증은 임시 데이터베이스에서 총 31개 항목을 확인합니다. 데스크톱·모바일·태블릿 캡처와 결과는 `artifacts/`에 있습니다. `python scripts/package_project.py`를 실행하면 소스·사진·글꼴을 포함한 `dist/StayGraph-LOTTE-AX.zip`을 다시 만들 수 있습니다.

- [프로젝트 허브](https://app.notion.com/p/40b959378b2281cb9aedd9d51d31ddc9)
- [데이터 구조·추천 입력 설계](https://app.notion.com/p/40b959378b2281dcb0b6cbbe9180f252)
- [파이프라인·온톨로지 활성 관계](https://app.notion.com/p/40c959378b2281dda067db352dfc3b07)
- [출장·기념일·신규 고객 시나리오](https://app.notion.com/p/40c959378b228158b851ef2a8e63e39e)
- [FastAPI 테스트 공식 문서](https://fastapi.tiangolo.com/tutorial/testing/)


## GraphRAG 근거 설명 (2026-11-03)

고객·관리자 추천 카드의 **추천 근거 살펴보기**에서 이유, 포함 혜택, 반려동물 정책 등을 질문합니다. 관리자에서는 인용 자료와 그래프 JSON을 내려받을 수 있습니다.

- 기존 필수조건 필터와 `0.65 × sigmoid(GNN) + 0.35 × 콘텐츠` 점수·순위를 그대로 유지합니다. GraphRAG는 별도 `/api/explain` 호출에서만 동작합니다.
- 현재 추천 상품을 시작점으로 `상품 → 정책/조건/근거 → 문장`을 2단계 탐색하고 질문 주제로 근거를 좁힙니다. 자료 문장은 합성 카탈로그의 구조화 필드와 검증된 추천 입력으로 만듭니다. 외부 호텔 문서를 인덱싱한 상태가 아닙니다.
- 로컬 Ollama의 설치된 모델만 사용합니다. 기본 자동 선택 순서는 qwen2.5:1.5b-instruct, qwen3:1.7b, qwen3:4b-instruct-2507-q4_K_M입니다. 모델 다운로드나 외부 API 호출은 없습니다. 모델 자체는 EXE에 포함되지 않습니다.
- LLM은 제공된 근거 ID를 선택하고 서버는 해당 원문 문장만 인용해 답변을 구성합니다. 자유 생성으로 요금·정책·순위를 바꾸지 못하도록 제한한 추출형 GraphRAG입니다. 미설치·오류·시간초과 시 원문 기반 답변으로 대체합니다.
- `AX_GRAPHRAG_MODEL=off`로 AI를 끄거나 설치된 로컬 모델 이름을 지정할 수 있습니다. 화면에서도 **내 PC의 AI로 근거 선택**을 끌 수 있습니다. 설정 변경은 프로그램 재시작 후 적용됩니다.
- 취소·환불·시설 운영 등 현재 카탈로그에 없는 정보는 확인 불가로 안내합니다. 추천 당시의 동의·보유기간·조건을 다시 검사하며 설명 생성 중 변경도 검사합니다. 온톨로지 또는 상품 정보가 달라지면 추천 갱신을 요청합니다.
- 설명용 요청은 메모리에 최대 128건, 15분 동안 유지하며 재시작하면 초기화됩니다. 설명 요청은 추천 노출 로그를 추가하지 않습니다. 기존 저장 온톨로지와 피드백에는 변경이 없습니다.
- Microsoft GraphRAG 패키지 전체를 도입한 것은 아닙니다. 임베딩 검색·문서 자동 추출·커뮤니티 요약·Global Search는 확장 설계이며 현재 구현에 포함되지 않습니다. 관리자 편집기의 노드 유형은 기존 Source/Preference로 유지합니다.

검증: `python -m unittest discover -s tests -q`, `python scripts/check_browser.py`.
실제 로컬 모델 응답은 `artifacts/graphrag-live-check.json`, 실행 파일은 `artifacts/exe-self-test.json`으로 확인합니다. 합성 환경 검증이며 실고객 예약 성과를 뜻하지 않습니다.
