---
guide: "0.1"
name: agent-skills
status: stable   # ← 확인 필요 (alpha | beta | stable | maintenance)
base: https://raw.githubusercontent.com/jiunbae/agent-skills/main/
links:
  repo: https://github.com/jiunbae/agent-skills
  issues: https://github.com/jiunbae/agent-skills/issues
  cli: https://github.com/Open330/agt
escalate_to: https://github.com/jiunbae/agent-skills/issues/new
---

# agent-skills — Agent Guide

AI 코딩 에이전트(Claude Code, Codex CLI, Gemini CLI)가 읽어 쓰는 **스킬 · 페르소나 · 훅 ·
전역 정적 컨텍스트**의 라이브러리입니다. 스킬 하나는 `SKILL.md` 한 장으로 완결되는 마크다운
모듈이고, 페르소나는 어떤 에이전트에나 그냥 붙여 넣을 수 있는 `.md` 한 장입니다. 설치와 관리는
별도 저장소인 `Open330/agt`의 `agt` CLI가 맡고, 이 저장소는 그 CLI가 내려받는 **콘텐츠의
단일 원본**입니다.

<!-- ↑ 확인 필요: 이 3문장을 에이전트가 그대로 읽습니다. -->

**Not for:** `agt` CLI·npm 패키지·릴리스 바이너리(→ `Open330/agt`) · 실제 개인 자격증명이나
서비스 값(`static/`은 `*.sample.*`만 배포) · 에이전트 런타임 자체(스킬을 실행하는 것은 호스트
에이전트지 이 저장소가 아님)

<!-- ↑ 확인 필요: 이 줄이 이 문서에서 가장 중요합니다. 아래 "확인 부탁" 참고. -->

## Docs — 어디를 볼까

| id | path | 이럴 때 찾는다 | size |
| --- | --- | --- | --- |
| overview | README.md#what-is-this | 스킬이 뭔지, 페르소나와 뭐가 다른지, 왜 CLI가 딴 저장소에 있는지 | S |
| quickstart | README.md#quickstart-for-agents | 에이전트에게 통째로 붙여 넣을 설치 지시문, 한 번에 다 깔기 | S |
| install | README.md#slowstart-for-humans | npx / npm -g / git clone, 셋 중 뭘 쓰나, 손으로 설치 | M |
| install-options | README.md#install-options | `--core` `--codex` `--hooks` `--link-static` `--copy` `--dry-run`이 각각 뭘 하나 | S |
| optin | README.md#opt-in-skills-not-in-core | 깔았는데 그 스킬만 없다, air-workbench가 안 보인다, 하나만 골라 깔기 | S |
| profiles | profiles.yml | core에 정확히 뭐가 들어 있나, dev/agents/full 차이, 프로필 직접 정의 | S |
| catalog | README.md#skills-catalog | 어떤 스킬이 있나, slack·k8s·notion·triton 되나, 그룹 이름 | M |
| personas | personas/README.md | 리뷰어 20종 전체, `type: planning`, frontmatter 필드, 우선순위 경로 | M |
| personas-use | README.md#personas | 페르소나를 Codex/Gemini에 물리기, `agt persona review`, cat으로 붙이기 | S |
| hooks | README.md#hooks | UserPromptSubmit / Stop, english-coach, prompt-logger, stop-capture | S |
| authoring | README.md#creating-your-own-skills-repo | 내 스킬 저장소 만들기, SKILL.md·PERSONA.md 필수 필드, AGT_DIR | L |
| ai-prompts | README.md#create-with-ai-prompts | 스킬·페르소나·프로필을 AI에게 시켜서 만들기(복붙 프롬프트) | L |
| static | static/README.md | `~/.agents` 아래 파일이 없다, sample을 어떻게 실파일로, VAULT/SECURITY/KOREAN | S |
| codex | codex-support/AGENTS.md | Codex가 스킬을 못 찾는다, `~/.codex/skills`를 건드리나, `.system` | S |
| cli | cli/README.md | `agent-skill` `agent-persona` `claude-skill` 옛 명령, `~/.local/bin` | S |
| migration | MIGRATION.md | 소스가 왜 두 저장소로 갈라졌나, 예전 설치가 여전히 되나, 체크아웃 심링크 | S |
| changelog | CHANGELOG.md | 언제 뭐가 깨졌나, 버전이 왜 semver가 아닌가, 고쳐진 버그 찾기 | L |
| tests | .github/workflows/tests.yml | 내 스킬 테스트가 CI에서 어떻게 돌아가나, 어디에 test 파일을 두나 | M |
| manifest | agt.toml | 설치 후에 뭐가 `~/.agents`로 복사되나, merge vs replace | S |
| readme-ko | README_ko.md | 위 내용의 한국어판 전체 | L |

## Code map — 무엇이 어디에

| path | 담긴 것 |
| --- | --- |
| `agents/` | 백그라운드·멀티에이전트 스킬 (background-*, rpf, air-workbench, incident-writer) |
| `development/` | 개발 도구 스킬 (git-commit-pr, playwright, grill-me, iac-deploy-prep 등) |
| `integrations/` | 외부 서비스 스킬 (slack, discord, notion, obsidian, kubernetes, vault-secrets 등) |
| `ml/` | 오디오·벤치마크·모델 동기화·Triton |
| `business/` `security/` `context/` `meta/` `common/` | 나머지 스킬 그룹. 각 `<group>/<skill>/SKILL.md`가 진입점 |
| `personas/` | 페르소나 `.md` 라이브러리 (리뷰용 + `type: planning`) |
| `hooks/` | Claude Code 훅 셸 스크립트와 등록부 `hooks.json` |
| `static/` | `~/.agents`로 링크되는 전역 컨텍스트. 실파일은 `.gitignore`, `*.sample.*`만 커밋 |
| `install.sh` `install.ps1` `install.cmd` `setup.sh` | 체크아웃/원격 설치기 |
| `cli/` | 레거시 호환 래퍼. 실제 CLI는 `Open330/agt` |
| `profiles.yml` `agt.toml` | 설치 프로필 정의, 설치 후 복사 규칙 |
| `codex-support/AGENTS.md` | Codex 디스커버리 경로 호환 메모 |

## Flow: onboard — 처음 설치한다 (default)

> Goal: 자기 에이전트(Claude Code 또는 Codex)에 core 스킬과 페르소나가 붙었고, 목록 명령으로
> 그것이 실제로 잡혔음을 눈으로 확인한 상태.

### Signals
- "설치", "깔았는데 안 뜬다", "core가 뭐냐", "npx", "처음인데"

### FAQ
- npm으로 뭘 전역 설치하기 싫은데 → `npx @open330/agt ...` 그대로 쓰면 됩니다. 설치 없이 같은
  명령이 전부 동작합니다. `docs: install` / `task: install-core-claude`
- 스킬은 깔았는데 Claude Code가 못 찾는다 → `--global` 없이 깔면 그 프로젝트의 `.claude/skills`
  에만 들어갑니다. 전역은 `--global`(=`-g`). `docs: install`
- Codex에서 스킬이 안 보인다 → Codex는 `.agents/skills/<skill>` 평면 레이아웃을 봅니다.
  `--agent codex`로 한 번 더 설치해야 합니다. 기본값은 `--agent claude`.
  `docs: codex` / `task: install-core-codex`
- core를 깔았는데 air-workbench가 없다 → 일부러 뺐습니다. 로컬 HTTP 서버와 승인 게이트가 있는
  스킬이라 opt-in입니다. 경로를 찍어 따로 깝니다. `docs: optin` / `task: install-one-skill`
- core에 정확히 뭐가 들어가나 → 7개(git-commit-pr, static-index, security-auditor,
  background-implementer/planner/reviewer, rpf). `docs: profiles`
- 스킬 하나만, 또는 그룹 하나만 깔고 싶다 → `--from jiunbae/agent-skills/<group>/<skill>` 또는
  `--profile dev|agents|ml`. `docs: optin` `docs: profiles`
- `~/.agents/`에 VAULT.md 같은 게 없다고 스킬이 멈춘다 → 실파일은 커밋되지 않습니다.
  `static/*.sample.md`를 복사해 실파일로 만드세요. `docs: static` / `task: link-static`
- 훅은 자동으로 안 깔리나 → 별도입니다. `./install.sh --hooks`, 체크아웃이 필요합니다.
  `docs: hooks` / `task: install-hooks`
- 심링크 말고 복사로 깔고 싶다 / 뭐가 바뀔지 먼저 보고 싶다 → `--copy`, `--dry-run`.
  `docs: install-options` / `task: preview-install`

### Docs
`quickstart` `install` `install-options` `profiles` `optin` `codex` `static`

### Tasks
`install-core-claude` `install-core-codex` `install-personas` `install-one-skill`
`preview-install` `install-hooks` `link-static`

## Flow: upgrade — 예전에 깔아둔 게 있다

> Goal: 예전 설치가 남긴 유령 스킬과 폐기된 명령을 정리하고, 지금 릴리스가 어떤 규칙으로
> 나오는지 알고 있는 상태.

### Signals
- "업데이트", "예전 버전", "명령이 없어졌다", "workflow-studio", "버전이 왜 이래"

### FAQ
- `agent-skill` / `agent-persona` / `claude-skill`이 아직 되는데 맞나 → 동작하지만 폐기
  예정입니다. 각각 `agt skill` / `agt persona` / `agt run`으로 옮기세요. `docs: cli` `docs: changelog`
- `workflow-studio`가 스킬 목록에 계속 남는다 → `agents/workflow-studio`가
  `agents/air-workbench`로 이름이 바뀌었고, 예전 설치본은 고아로 남습니다. 한 번만 지우면
  됩니다. `--codex`를 빼면 Codex 쪽 심링크가 살아남습니다. `task: remove-workflow-studio`
- `curl ... | bash -s -- --core`가 `unknown option`으로 exit 1 난다 → `setup.sh`는 이제 파일로
  받아 실행하는 형태로 문서화됩니다. 파이프 형태에 딸린 `-s --` 구분자를 빼야 합니다.
  `docs: changelog` `docs: migration`
- 버전이 왜 `v2026.08.22.1`인가, semver가 아닌가 → CalVer입니다. 태그 날짜 + 같은 날 순번.
  SemVer를 따르지 않으니 숫자로 호환성을 추정하지 마세요. `docs: changelog`
- Rust 소스랑 npm 패키지가 저장소에서 사라졌다 → `Open330/agt`로 분리됐습니다. 이 저장소는
  `@open330/agt`를 절대 퍼블리시하지 않습니다. `docs: migration`
- `stop-capture` 훅이 설치가 안 됐었다 → `hooks.json`에 등록되지 않아 `--hooks`가 지나쳤습니다.
  등록됐으니 훅을 다시 설치하면 3개가 잡힙니다. `docs: changelog` / `task: install-hooks`
- Linux에서 `vault-secrets`가 이유 없이 거부했었다 → `stat -f || stat -c` 폴백 버그였고
  고쳐졌습니다. 최신으로 올리세요. `docs: changelog`

### Docs
`changelog` `migration` `cli`

### Tasks
`remove-workflow-studio` `install-hooks`

## Flow: integrate — Claude Code 말고 다른 데 붙인다

> Goal: Codex CLI나 임의의 에이전트가 이 저장소의 스킬·페르소나·정적 컨텍스트를 자기
> 디스커버리 경로에서 읽고 있고, 그 과정에서 기존 시스템 스킬이 깨지지 않은 상태.

### Signals
- "Codex", "Gemini", "다른 에이전트", "`.agents/skills`", "시스템 스킬 덮어쓰나"

### FAQ
- `--codex`가 `~/.codex/skills`를 통째로 갈아엎나 → 아닙니다. 선택한 스킬만
  `~/.agents/skills`에 개별 링크하고, Codex 자체 시스템 스킬과 `.system`은 건드리지 않습니다.
  `docs: codex` `docs: install-options`
- Codex는 스킬을 어디서 찾나 → 사용자 전역 `~/.agents/skills/<skill>/SKILL.md`, 저장소
  `.agents/skills/<skill>/SKILL.md`, 그리고 Codex가 자체 관리하는 시스템 경로. `docs: codex`
- Claude도 Codex도 쓰는데 두 번 깔아야 하나 → 네. 같은 명령을 `--agent codex`로 한 번 더.
  `task: install-core-codex`
- 페르소나를 agt 없이 아무 에이전트에 물릴 수 있나 → 그냥 `.md`입니다.
  `cat personas/security-reviewer.md | <에이전트>`로 충분합니다. `docs: personas-use`
- 같은 이름 페르소나가 여러 군데 있으면 → `.agents/personas`(프로젝트) > `~/.agents/personas`
  (사용자) > `personas/`(번들) 순. `docs: personas-use`
- 설치 후에 `~/.agents`로 뭐가 자동 복사되나 → `agt.toml`의 `[[setup.copy]]`가 `static`을
  merge 전략으로 복사합니다(기존 파일은 건드리지 않음). 페르소나는 자동 복사되지 않습니다.
  `docs: manifest`
- `~/.agents/skills`가 static 링크에 덮이지 않나 → `--link-static`은 `static/*` 항목만 개별
  링크하고 `~/.agents/skills`는 보존합니다. `docs: install-options` / `task: link-static`

### Docs
`codex` `manifest` `personas-use` `install-options` `static`

### Tasks
`install-core-codex` `link-static`

## Flow: authoring — 스킬이나 페르소나를 직접 쓴다

> Goal: 새 스킬/페르소나가 규약에 맞는 디렉터리와 frontmatter를 갖췄고, 로컬에서 발견되며,
> CI가 도는 위치에 테스트가 있는 상태.

### Signals
- "스킬 만들기", "SKILL.md", "PERSONA.md", "내 저장소", "기여", "테스트 어디에"

### FAQ
- 스킬 하나의 최소 구성은 → `<group>/<skill>/SKILL.md` 하나. `scripts/`, `templates/`는 선택.
  `docs: authoring`
- `description`을 어떻게 써야 에이전트가 제대로 부르나 → 무엇을 하는지 + 언제 트리거되는지 +
  **언제 트리거되면 안 되는지**를 한 문장에 담습니다. 제외 조건이 핵심입니다.
  `docs: authoring` `docs: codex`
- 페르소나는 폴더인가 파일인가 → 둘 다 됩니다. `personas/my-expert.md` 단일 파일도,
  `personas/my-reviewer/PERSONA.md`도 발견됩니다. `docs: authoring` `docs: personas`
- 내 저장소를 agt가 보게 하려면 → `export AGT_DIR=~/my-skills`, 또는 `~/.agent-skills`로 클론.
  남에게는 `--from you/my-skills`. `docs: authoring`
- 테스트를 어디에 두나 → `<group>/<skill>/tests/test_*.py`. CI가 깊이 3에서 `tests` 디렉터리를
  찾아 각 스킬 루트에서 실행하므로 스크립트 상대 경로가 그대로 맞습니다.
  `docs: tests` / `task: run-skill-tests`
- 파이썬이 아닌 테스트도 되나 → `tests/run.sh` 같은 형태를 워크플로가 목록으로 들고 있습니다.
  새로 추가하면 그 목록에 넣어야 합니다. `docs: tests`
- 프로필에 내 스킬을 넣으려면 → `profiles.yml`에 `skills:`(개별 경로)나 `groups:`(그룹 통째)로
  선언합니다. `docs: profiles` `docs: authoring`
- 처음부터 손으로 쓰기 싫다 → 스킬·페르소나·프로필·저장소 부트스트랩용 복붙 프롬프트가 README에
  접혀 있습니다. `docs: ai-prompts`
- CLI를 고치고 싶다 → 여기가 아니라 `Open330/agt`입니다. `docs: migration`

### Docs
`authoring` `ai-prompts` `personas` `profiles` `tests`

### Tasks
`run-skill-tests` `list-skills`

## Tasks

### install-core-claude — Claude Code에 core 설치
```yaml
id: install-core-claude
steps:
  - run: npx @open330/agt skill install --profile core --from jiunbae/agent-skills --global
    effects: ~/.claude/skills 아래에 core 프로필의 스킬 7개를 설치한다
verify: npx @open330/agt skill list
```

### install-core-codex — Codex에 같은 core 설치
```yaml
id: install-core-codex
steps:
  - run: npx @open330/agt skill install --profile core --from jiunbae/agent-skills --global --agent codex
    effects: ~/.agents/skills 아래에 스킬을 개별 링크한다. Codex 시스템 스킬은 건드리지 않는다
verify: npx @open330/agt skill list --agent codex
```

### install-personas — 페르소나 전역 설치
```yaml
id: install-personas
steps:
  - run: npx @open330/agt persona install --global --from jiunbae/agent-skills
    effects: ~/.agents/personas 에 페르소나 파일을 설치한다
verify: npx @open330/agt persona list
```

### install-one-skill — 카탈로그에서 하나만 설치
```yaml
id: install-one-skill
steps:
  - run: npx @open330/agt skill install --from jiunbae/agent-skills/agents/air-workbench --global
    effects: 전역 스킬 디렉터리에 그 스킬 하나만 추가한다
  - note: 경로의 뒷부분을 바꾸면 다른 항목에도 그대로 쓸 수 있다 (예 development/playwright)
verify: npx @open330/agt skill list
```

### preview-install — 바꾸지 않고 미리 보기
```yaml
id: preview-install
requires: 저장소 체크아웃
steps:
  - run: ./install.sh --core --dry-run
    effects: 없음. 무엇이 설치될지만 출력한다
verify: ./install.sh --list
```

### install-hooks — Claude Code 훅 설치
```yaml
id: install-hooks
requires: 저장소 체크아웃
steps:
  - run: ./install.sh --hooks
    effects: hooks/hooks.json에 등록된 훅 3개를 Claude Code 설정에 연결한다. 이후 모든 프롬프트 제출과 응답 종료에 스크립트가 끼어든다
verify: ./install.sh --list
```

### link-static — 전역 정적 컨텍스트 연결
```yaml
id: link-static
requires: 저장소 체크아웃
steps:
  - run: ./install.sh --link-static
    effects: static/* 항목을 ~/.agents 아래에 개별 심링크한다. ~/.agents/skills는 보존된다
  - note: 실제 값 파일은 커밋되지 않는다. static/<NAME>.sample.md 를 <NAME>.md 로 복사해 채운다
verify: ./install.sh --list
```

### remove-workflow-studio — 이름 변경 전의 고아 복사본 제거
```yaml
id: remove-workflow-studio
requires: 저장소 체크아웃
steps:
  - run: ./install.sh --codex --uninstall agents/workflow-studio
    effects: Claude와 Codex 양쪽에서 옛 이름의 설치본을 지운다. --codex 를 빼면 Codex 심링크가 남는다
verify: ./install.sh --list
```

### run-skill-tests — 스킬 하나의 테스트 실행
```yaml
id: run-skill-tests
requires: 저장소 체크아웃, python
steps:
  - run: cd <group>/<skill> && python -m unittest discover -s tests -v
    effects: 없음. CI가 각 스킬 루트에서 실행하는 것과 같은 형태다
verify: cd <group>/<skill> && python -m unittest discover -s tests -v
```

### list-skills — 무엇이 발견되는지 확인
```yaml
id: list-skills
steps:
  - run: npx @open330/agt skill list
    effects: 없음
verify: npx @open330/agt skill list
```

## Glossary

| 용어 | 뜻 |
| --- | --- |
| 스킬 (skill) | `<group>/<skill>/SKILL.md` 하나로 완결되는 능력 모듈. frontmatter의 `description`이 호출 조건을 정한다 |
| 그룹 (group) | 최상위 카테고리 디렉터리. `agents`, `development`, `integrations`, `ml`, `business`, `security`, `context`, `meta`, `common` |
| 페르소나 (persona) | 리뷰·기획 시 에이전트가 뒤집어쓰는 정체성 `.md`. `type: review` · `planning` · `implementation` |
| 프로필 (profile) | `profiles.yml`에 정의된 설치 묶음. `core`가 기본 |
| core | 모든 워크스페이스에 넣을 만한 스킬 7개. air-workbench와 context-manager는 여기 없다 |
| static | `~/.agents`로 링크되는 전역 컨텍스트. 실파일은 gitignore, 저장소에는 `*.sample.*`만 |
| 훅 (hook) | Claude Code의 `UserPromptSubmit` / `Stop` 이벤트에 붙는 셸 스크립트 |
| agt | 설치·실행 CLI. 소스는 `Open330/agt`, 콘텐츠는 이 저장소 |
| CalVer | `vYYYY.MM.DD.N` 태그 규칙. SemVer가 아니므로 숫자로 호환성을 읽지 말 것 |

## Policy

```yaml
answer_style: "간결하게. 문단보다 목록."
citations: required
max_reads_per_answer: 2
prefer: "설치·경로 질문은 README 앵커, 깨진 동작은 CHANGELOG를 먼저 본다"
```
