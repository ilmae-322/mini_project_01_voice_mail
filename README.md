# 미니 프로젝트 #1 — 음성 비즈니스 메일 자동화 에이전트

> **멀티모달 음성 분석과 자가 검증(Self-Correction) 기반 이메일 자동 발송 파이프라인**

녹음한 음성 메모에서 LLM이 **수신자 정보 · 용건 · 마감 기한**을 스스로 추출하고, 주소록을 자동 동기화한 뒤,
비즈니스 서식에 맞춘 이메일을 **자가 품질 검수 루프**로 다듬어 최종 발송하는 LangGraph 에이전트입니다.
실행 상태는 노드마다 PostgreSQL에 저장되어 REST API로 이력을 조회할 수 있습니다.

## 목차

1. [구현 목표](#1-구현-목표)
2. [워크플로우 아키텍처](#2-워크플로우-아키텍처)
3. [기술 스택](#3-기술-스택)
4. [폴더 구조](#4-폴더-구조)
5. [단계별 구현 내용](#5-단계별-구현-내용)
6. [API 명세](#6-api-명세)
7. [실행 방법](#7-실행-방법)
8. [실행 결과](#8-실행-결과)
9. [설계 포인트와 한계](#9-설계-포인트와-한계)

---

## 1. 구현 목표

| # | 목표 | 구현 위치 |
| --- | --- | --- |
| 1 | `init_chat_model` 멀티모달 모델의 네이티브 오디오 입력(Audio-in) 처리 | `nodes.process_audio`, `shared/core/llm.py` |
| 2 | 정형 데이터 추출(Entity Extraction)을 통한 상태 누적 및 주소록 자동 갱신 | `state.py`, `nodes.sync_contacts`, `contacts.py` |
| 3 | 조건부 엣지를 활용한 품질 평가 및 재생성 루프(Self-Correction) | `nodes.critique_draft`, `nodes.refine_draft`, `edges.py` |
| 4 | `AsyncPostgresSaver` 비동기 상태 저장 및 FastAPI REST API 서빙 | `main.py`, `router.py`, `service.py` |

## 2. 워크플로우 아키텍처

```
[START]
   │
   ▼
[1. process_audio]   오디오 분석 & 엔티티 추출 (Gemini, 오디오 직접 입력)
   │                 - 음성 전사 원문 / 수신자 이름·언급된 이메일 / 마감 기한 / 제목·본문 초안
   ▼
[2. sync_contacts]   주소록 조회 및 자동 동기화
   │                 - matched / updated / registered
   ▼
┌─▶[3. critique_draft]   비즈니스 품질 검수 (Critic) — 공손함·마감 명시·간결함, 1~5점
│    │
│    ▼
│  <route_after_critique>
│    ├─ score >= 4  또는  iteration_count >= 2 ──▶ [5. send_email] ──▶ [END]
│    │                                              (PostgreSQL에 최종 상태 스냅샷 저장)
│    └─ 그 외 ──▶ [4. refine_draft]  피드백 반영 재작성, iteration_count + 1
│                     │
└─────────────────────┘
```

| 노드 | 역할 | 모델 |
| --- | --- | --- |
| `process_audio` | 오디오 → 전사 원문 · 수신자 · 마감 · 제목 · 본문 구조화 추출 | `gemini-3.5-flash` |
| `sync_contacts` | 주소록 매칭 및 신규 등록·갱신 | — |
| `critique_draft` | 비즈니스 메일 규칙 기준 1~5점 채점 + 피드백 | `gpt-6-luna` |
| `refine_draft` | 피드백 반영 재작성, `iteration_count` 증가 | `gpt-6-luna` |
| `send_email` | 최종 메일 콘솔 로깅, 발송 상태 기록 | — |

## 3. 기술 스택

| 영역 | 기술 스택 |
| --- | --- |
| Agent Orchestration | LangGraph, LangChain Core |
| Model | `init_chat_model` — Gemini 3.5 Flash (오디오 입력), gpt-6-luna (검수·보완) |
| Backend & Serving | FastAPI, Uvicorn, Pydantic, pydantic-settings |
| Frontend | Jinja2 (서버 사이드 렌더링), python-multipart (폼 처리) |
| State Persistence | PostgreSQL (`langgraph-checkpoint-postgres` / `AsyncPostgresSaver`) |

## 4. 폴더 구조

```
mini_project_01_voice_mail/
├── run.py                       # 서버 실행 (Windows 이벤트 루프 대응)
├── .env.example                 # 환경변수 템플릿 (.env 는 커밋 제외)
├── data/
│   ├── contacts.json            # 주소록 (contacts_db)
│   └── audio/                   # 음성 파일 (sample_known.wav, sample_new.wav)
├── docs/images/                 # 실행 결과 캡처
├── tests/                       # pytest (API 키 · DB 없이 실행)
└── src/
    ├── main.py                  # FastAPI 앱, lifespan 에서 AsyncPostgresSaver.setup()
    ├── templates/
    │   ├── base.html            # 공통 레이아웃 (라이트/다크 모드)
    │   ├── index.html           # 실행 폼 · 이력 조회 · 최근 실행 목록
    │   └── result.html          # 메일 미리보기 · 실행 경로 · 검수 이력 · 주소록
    ├── shared/core/
    │   ├── config.py            # Settings (.env → 모델·DB·도메인 설정)
    │   ├── llm.py               # 모델 팩토리, 오디오 content block 생성
    │   ├── schemas.py           # 공통 응답 APIResponse[T]
    │   ├── exceptions.py        # 커스텀 예외 계층
    │   ├── exception_handlers.py# 전역 예외 → 표준 응답 변환
    │   └── logger.py
    └── voice_mail/
        ├── state.py             # VoiceMailState (TypedDict) + 구조화 출력 스키마
        ├── prompts.py           # 노드별 프롬프트
        ├── nodes.py             # 5개 노드
        ├── edges.py             # 조건부 분기 (PASS_SCORE, MAX_ITERATIONS)
        ├── contacts.py          # 주소록 저장소, 이름 정규화, 기본 이메일 규칙
        ├── graph.py             # StateGraph 조립 및 컴파일
        ├── service.py           # ainvoke 실행 / 이력 조회
        ├── schemas.py           # API 요청·응답 DTO
        ├── router.py            # REST API (JSON)
        └── ui_router.py         # Jinja2 화면 라우터 (HTML)
```

## 5. 단계별 구현 내용

### Step 1. State 스키마 설계 및 인프라 구축

**PostgreSQL** — Docker 로 실행한 PostgreSQL 을 체크포인터 저장소로 사용합니다.
서버 시작 시 `checkpointer.setup()` 이 `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` 테이블을 생성합니다.

**VoiceMailState** (`state.py`) — 그래프 전체가 공유하는 상태입니다. 각 노드는 바뀐 필드만 반환하고 LangGraph 가 병합합니다.

| 단계 | 필드 |
| --- | --- |
| 입력 | `audio_path` |
| 1. 추출 | `transcript`, `recipient_name`, `mentioned_email`, `deadline`, `subject`, `body` |
| 2. 주소록 | `recipient_email`, `contact_status`, `contacts` (갱신된 주소록 스냅샷) |
| 3~4. 검수 루프 | `quality_score`, `feedback`, `iteration_count`, `critique_history` |
| 5. 발송 | `status`, `sent_at` |

`critique_history` 는 `Annotated[list[dict], add]` 리듀서를 사용해, 검수할 때마다 회차별 점수·피드백이 덮어써지지 않고 누적됩니다.

LLM 출력은 Pydantic 스키마(`AudioExtraction`, `Critique`, `EmailDraft`)와 `with_structured_output` 으로 받아 형식을 보장합니다.

### Step 2. 에이전트 노드 구현

**① `process_audio` — 오디오 분석 및 엔티티 추출**
- 음성을 별도 STT 로 변환하지 않고, 파일을 base64 오디오 content block 으로 만들어 지시문과 함께 Gemini 에 직접 전달합니다.
  ```python
  HumanMessage(content=[
      {"type": "text", "text": EXTRACTION_PROMPT},
      {"type": "audio", "base64": "...", "mime_type": "audio/wav"},
  ])
  ```
- 한 번의 호출로 전사 원문 · 수신자 · 언급된 이메일 · 마감 기한 · 제목 · 본문을 구조화 추출합니다.
- 프롬프트 규칙: 호칭·직급 제외, 말로 읽은 이메일 변환(`골뱅이` → `@`, `점` → `.`), 음성에 없는 사실 생성 금지.

**② `sync_contacts` — 주소록 자동 동기화** (`data/contacts.json`)

| 주소록 | 음성 속 이메일 | 결과 |
| --- | --- | --- |
| 있음 | 없음 / 주소록과 같음 | `matched` — 주소록 이메일 바인딩 |
| 있음 | 주소록과 다름 | `updated` — 언급된 이메일로 갱신 |
| 없음 | 있음 | `registered` — 언급된 이메일로 신규 등록 |
| 없음 | 없음 | `registered` — 기본 규칙 이메일로 신규 등록 |

- 이름 정규화: `정승진 님`, `민지원 팀장님` → `정승진`, `민지원` / 공백 차이 무시 (`최 유림` == `최유림`)
- 형식이 올바르지 않은 이메일(전사 오류)은 무시하고 다음 규칙으로 넘어갑니다.
- **기본 이메일 규칙**: 한글 이름을 로마자로 변환해 `{이름}.{성}@{DEFAULT_EMAIL_DOMAIN}` (예: 최유진 → `yujin.choe@company.com`)

**③ `critique_draft` — 품질 검수 (Critic)**
- 공손한 어조(`polite`), 마감 일정 명시(`has_deadline`), 간결한 요청(`concise`) 세 항목을 판정하고 1~5점을 채점합니다.
- **점수 보정**: 체크 항목이 하나라도 `False` 인데 LLM 이 4점 이상을 준 경우 3점으로 낮춥니다. (원래 점수는 `llm_score` 로 이력에 보존)

**④ `refine_draft` — 초안 보완**
- 검수 피드백과 **음성 전사 원문**을 함께 전달해, 지적 사항은 고치되 원문에 없는 사실은 추가하지 않도록 합니다.
- 재작성 후 `iteration_count` 를 1 증가시킵니다.

**⑤ `send_email` — 메일 발송**
- 실제 발송 대신 수신자 · 제목 · 점수 · 본문을 콘솔에 로깅하고 `status`, `sent_at` 을 기록합니다.
- 품질 기준 통과(`발송 완료`)와 보완 한도 도달(`발송 완료 (품질 기준 미달 …)`)을 구분해 기록합니다.
- 수신자 이메일이 없으면 `발송 보류` 로 기록합니다.

### Step 3. 조건부 분기와 루프 제어

```python
PASS_SCORE = 4
MAX_ITERATIONS = 2

def route_after_critique(state) -> Literal["send_email", "refine_draft"]:
    if state.get("quality_score", 0) >= PASS_SCORE:       # 품질 기준 통과
        return "send_email"
    if state.get("iteration_count", 0) >= MAX_ITERATIONS: # 보완 한도 도달 → 무한 루프 방지
        return "send_email"
    return "refine_draft"                                 # 보완 후 critique_draft 로 순환
```

| quality_score | iteration_count | 다음 노드 |
| --- | --- | --- |
| 4 이상 | — | `send_email` |
| 3 이하 | 0, 1 | `refine_draft` |
| 3 이하 | 2 | `send_email` (한도 도달) |

### Step 4. AsyncPostgresSaver 연동 및 FastAPI 서빙

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncPostgresSaver.from_conn_string(settings.checkpointer_conn_string) as checkpointer:
        await checkpointer.setup()
        app.state.graph = build_graph(checkpointer)
        yield
```
- 연결 문자열에 `connect_timeout` 을 붙여 DB 가 꺼져 있을 때 무한 대기하지 않습니다.
- `CHECKPOINTER_BACKEND=memory` 로 설정하면 DB 없이 `InMemorySaver` 로 개발할 수 있습니다.

### Jinja2 화면

REST API 와 같은 서비스 함수(`service.process`, `service.get_history`)를 사용하고, 결과를 서버에서 렌더링합니다.

| 경로 | 화면 |
| --- | --- |
| `GET /` | 실행 폼(음성 파일 자동완성, 기본 thread_id 자동 생성) · 이력 조회 · 최근 실행 목록 |
| `POST /ui/process` | 폼 제출 → 실행 → 결과 페이지로 303 리다이렉트 (PRG 패턴, 새로고침 시 중복 실행 방지) |
| `GET /ui/threads/{thread_id}` | 결과 페이지 |
| `GET /ui/audio/{filename}` | 원본 음성 재생 (`data/audio` 밖 경로 접근 차단) |

결과 페이지 구성
- **요약 카드**: 최종 품질 점수, 보완 횟수, 주소록 처리 결과, 발송 시각
- **최종 메일**: 받는 사람 · 제목 · 마감 기한 · 본문 미리보기
- **원본 음성**: 오디오 플레이어 + 전사 원문 + 언급된 이메일
- **실행 경로**: 실제로 거친 노드 순서 (예: 오디오 분석 → 주소록 동기화 → 품질 검수 3점 → 초안 보완 1회차 → 품질 검수 5점 → 메일 발송)
- **품질 검수 이력**: 회차별 점수(LLM 점수 보정 여부), 체크 항목 ✓/✗, 피드백
- **주소록**: 실행 후 주소록, 이번 수신자 행 강조

입력 오류(파일 없음, 잘못된 thread_id, 모델 호출 실패)는 JSON 대신 화면 상단 알림으로 표시합니다.

## 6. API 명세

모든 응답은 공통 형식 `{ success, code, message, data, errors, responded_at }` 을 따릅니다.

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| `POST` | `/v1/voice-mail/process` | 음성 파일 경로와 `thread_id` 로 파이프라인 전체를 비동기 실행 (`ainvoke`) |
| `GET` | `/v1/voice-mail/{thread_id}/history` | 단계별 실행 이력 + 최종 상태(완성된 메일, 갱신된 주소록) 조회 |
| `GET` | `/v1/system/health` | 헬스 체크 |

`thread_id` 는 URL 경로에 쓰이므로 영문 · 한글 · 숫자 · `_` · `-` · `.` 만 허용합니다.

### POST `/v1/voice-mail/process`

요청
```json
{ "audio_path": "data/audio/sample_known.wav", "thread_id": "mail-001" }
```

응답 `data` (예시)
```json
{
  "thread_id": "mail-001",
  "recipient_name": "정승진",
  "recipient_email": "seungjin.chung@company.com",
  "contact_status": "matched",
  "subject": "[검토 요청] 3분기 마케팅 예산안 검토 부탁드립니다",
  "body": "정승진 님, 안녕하세요. ...",
  "quality_score": 5,
  "iteration_count": 1,
  "status": "발송 완료"
}
```

### GET `/v1/voice-mail/{thread_id}/history`

응답 `data` 구조
```json
{
  "thread_id": "mail-001",
  "final_state": { "transcript": "...", "subject": "...", "body": "...", "contacts": { "...": "..." },
                   "critique_history": [ { "iteration": 0, "score": 3, "llm_score": 4, "failed_checks": ["has_deadline"], "feedback": "..." } ],
                   "status": "발송 완료", "sent_at": "..." },
  "steps": [ { "step": 0, "next": ["process_audio"], "quality_score": null, "iteration_count": null, "created_at": "..." } ]
}
```

### 오류 응답

| 상태 | code | 상황 |
| --- | --- | --- |
| 422 | `REQUEST_VALIDATION_ERROR` | 필수 값 누락 · 빈 문자열 (필드별 오류 맵 반환) |
| 404 | `AUDIO_NOT_FOUND` | 음성 파일 경로가 존재하지 않음 |
| 404 | `THREAD_NOT_FOUND` | 실행 이력이 없는 `thread_id` |
| 502 | `EXTERNAL_SERVICE_ERROR` | 모델 호출 실패 (API 키 · 쿼터 · 네트워크) |
| 502 | `AUDIO_EXTRACTION_FAILED` | 음성에서 메일 정보를 추출하지 못함 |
| 500 | `INTERNAL_SERVER_ERROR` | 처리되지 않은 서버 오류 |

## 7. 실행 방법

**1) 환경변수 설정**
```bash
cp .env.example .env
```
| 변수 | 설명 |
| --- | --- |
| `GOOGLE_API_KEY` | Google AI Studio 에서 발급 (음성 분석) |
| `OPENAI_API_KEY` | 검수 · 보완 모델 |
| `DATABASE_URL` | 기본값 `postgresql://postgres:postgres@localhost:5432/postgres` |
| `CHECKPOINTER_BACKEND` | `postgres` (기본) / `memory` |
| `DEFAULT_EMAIL_DOMAIN` | 기본 이메일 규칙 도메인 (기본 `company.com`) |

> `.env` 는 `.gitignore` 에 등록되어 있어 API 키와 DB 계정 정보가 커밋되지 않습니다.

**2) PostgreSQL 실행** — Docker 컨테이너를 5432 포트로 실행합니다.

**3) 의존성 설치 및 서버 실행**
```bash
uv sync
uv run python run.py              # 포트 변경: PORT=8010 uv run python run.py
```
- 화면: http://127.0.0.1:8000/
- API 문서(Swagger): http://127.0.0.1:8000/docs

> Windows 에서 `uvicorn` 명령으로 직접 실행하면 psycopg 비동기 연결이 기본 `ProactorEventLoop` 에서 동작하지 않아 DB 연결이 실패합니다.
> `run.py` 는 `SelectorEventLoop` 로 서버를 띄워 이 문제를 해결합니다.

**4) 테스트 실행** — API 키와 DB 없이 가짜 모델 · `InMemorySaver` · 임시 주소록으로 실행됩니다.
```bash
uv run pytest -q
```

| 파일 | 검증 내용 |
| --- | --- |
| `test_edges.py` | 분기 경계값 (4점 통과, 2회 한도), 명세 기준값 고정 |
| `test_contacts.py` | 이름 정규화, 공백 무시 조회, 이메일 형식 검증, 기본 이메일 규칙 |
| `test_nodes.py` | 노드별 반환값, 주소록 7가지 경우, 점수 보정, 모델 오류 → 502 |
| `test_graph.py` | 전체 루프 3가지 경로 (바로 통과 / 1회 보완 / 한도 도달), 이력 누적 |
| `test_api.py` | REST API 응답 · 오류 코드, Jinja2 화면 렌더링 · 리다이렉트, 경로 탈출 차단 |

**5) 샘플 음성으로 실행**

| 파일 | 내용 | 기대 결과 |
| --- | --- | --- |
| `data/audio/sample_known.wav` | 정승진에게 다음 주 금요일 오후 6시까지 3분기 마케팅 예산안 검토 회신 요청 | `matched` |
| `data/audio/sample_new.wav` | 최유림(주소록과 다른 이메일을 말로 언급)에게 화요일 오전까지 회의 자료 공유 요청 | `updated` |

## 8. 실행 결과

<!-- 캡처 이미지를 docs/images/ 에 저장한 뒤 경로를 맞춰 주세요 -->

**① 음성 메일 처리 결과 화면**

![process](docs/images/01_process.png)

**② 품질 검수 루프 콘솔 로그**

![console](docs/images/02_console_log.png)

**③ 실행 이력 조회 (GET /history)**

![history](docs/images/03_history.png)

**④ 주소록 자동 갱신 (contacts.json)**

![contacts](docs/images/04_contacts.png)

## 9. 설계 포인트와 한계

**설계 포인트**
- **역할별 모델 분리** — 오디오 입력이 필요한 추출은 Gemini, 텍스트 검수·보완은 gpt-6-luna 로 분리하고 모두 `init_chat_model` 로 생성해 `.env` 만 바꿔 교체할 수 있습니다.
- **구조화 출력** — 모든 LLM 응답을 Pydantic 스키마로 받아 파싱 오류 없이 상태에 병합합니다.
- **점수 보정** — 체크 항목 판정과 종합 점수가 모순될 때 기준 미달 메일이 통과하지 않도록 상한을 둡니다.
- **기준값 단일 관리** — `PASS_SCORE`, `MAX_ITERATIONS` 를 `edges.py` 에서만 정의하고 발송 노드도 같은 값을 사용합니다.
- **환각 방지** — 보완 단계에서 음성 원문을 함께 전달해 날짜·금액 등의 사실이 바뀌지 않게 합니다.
- **표준 예외 처리** — 외부 모델 오류는 502, 리소스 없음은 404 로 변환하고 상세 원인은 서버 로그에만 남깁니다.

**한계**
- 실제 메일은 발송하지 않고 콘솔 로깅으로 대체합니다.
- 기본 이메일 규칙은 관용 표기(최 → Choi)와 두 글자 성(남궁 등)을 반영하지 않습니다. 필요하면 `contacts.json` 에서 수정합니다.
- 주소록은 JSON 파일이므로 동시 요청이 많은 환경에는 DB 테이블로 옮기는 것이 적합합니다.
- 같은 `thread_id` 로 다시 실행하면 `critique_history` 가 이전 실행 기록 뒤에 누적되므로, 음성 메모마다 새 `thread_id` 사용을 권장합니다.
