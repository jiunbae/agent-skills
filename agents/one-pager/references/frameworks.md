# 알려진 방법론과 원페이저의 관계

PTBMF를 문제·가설·성공 기준·Andon의 출발점으로 삼는다. 아래 방법론은 작업에서 실제로 필요한 판단을 정교하게 만들 때 참고한다.

| 방법론 | 이번 양식에 반영한 부분 | 도움이 되는 질문 |
| --- | --- | --- |
| Lean A3 | 현재 상태, 원인 가정, 대응과 후속 확인을 연결한다. | 어떤 관측이 원인 가정을 지지하는가? 대응 후 같은 문제를 어떻게 다시 확인할 것인가? [Lean Enterprise Institute의 A3 가이드](https://www.lean.org/lexicon-terms/a3-report/) |
| Amazon Working Backwards | 문제와 목표를 구체적인 고객·운영 담당자의 경험으로 표현하고 관찰 근거를 붙인다. | 바뀐 뒤 이 사람이 어느 순간에 무엇을 다르게 할 수 있는가? [AWS 원문](https://aws.amazon.com/executive-insights/content/product-management-at-amazon/) |
| Basecamp Shape Up | 시간·인력 한도, 최소 산출물, 제외할 범위와 큰 불확실성을 제안 단계에서 드러낸다. | 이 정도 시간만 쓸 가치가 있다면 어디까지가 의미 있는 첫 결과인가? [Write the Pitch](https://basecamp.com/shapeup/1.5-chapter-06) · [Set Boundaries](https://basecamp.com/shapeup/1.2-chapter-03) |
| Atlassian DACI | 제안을 정리하는 사람과 결정권자를 구분하고, 결정의 내용과 필요한 시점을 명시한다. | 검토 의견을 모으는 사람과 최종 결정을 하는 사람은 각각 누구인가? [DACI](https://www.atlassian.com/team-playbook/plays/daci) |
| DORA Small Batches · INVEST | 기술 분해가 필요해도 먼저 독립적으로 확인할 수 있는 작은 사용자 흐름을 설계한다. | 각 작업자의 산출물이 합쳐졌을 때 어느 시점에 실제 사용 경로를 검증할 수 있는가? [Working in small batches](https://dora.dev/capabilities/working-in-small-batches/) |
| Anthropic Orchestrator–Workers · Evaluator–Optimizer | 부모가 분해·통합을 책임지고, 필요할 때 기준을 공유한 검토자가 반례를 찾는다. | 분업이 실행을 앞당기는가? 평가자가 발견한 문제가 어떤 기준을 바꾸는가? [Building effective agents](https://www.anthropic.com/research/building-effective-agents) |
| Microsoft Research의 실험 설계 | 효과 판정, 부작용 관찰, 데이터 품질 확인을 계획하고 대응이 필요한 조건을 Andon에 연결한다. | 주 지표가 개선돼도 어떤 경우에 확장을 보류하는가? 데이터가 유효하다는 증거는 무엇인가? [실험 전 설계](https://www.microsoft.com/en-us/research/articles/patterns-of-trustworthy-experimentation-pre-experiment-stage/) · [실험 중 모니터링](https://www.microsoft.com/en-us/research/articles/patterns-of-trustworthy-experimentation-during-experiment-stage/) |

작은 구현은 문제·결과·확인 방법으로 시작할 수 있다. 여러 팀이 합의해야 하면 결정권과 한도를 보강한다. 구현 후의 효과까지 목표라면 계측과 효과 판단 방법을 추가한다.

## 검증과 위임에 참고한 방법

- **검증.** 합의한 결과와 실제 관측한 증거를 연결하고, 대체 확인이 어떤 범위까지 확인했는지 드러낸다. [Anthropic의 에이전트 평가](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
- **위임.** 목표에서 하위 과제를 찾고, 각 과제에서 그 과제가 필요한 이유를 다시 확인한다. [GitHub Spec Kit의 명세·계획·과제 정합성 검사](https://github.com/github/spec-kit/blob/main/docs/reference/agentic-sdd.md)
- **재개.** 진행 기록을 필요한 상태와 근거를 찾는 단서로 사용한다. [Anthropic의 에이전트 메모리](https://www.anthropic.com/research/components-of-agent-memory)

## 스킬 유지보수

이 스킬을 수정할 때는 작은 요청, 사람의 결정이 필요한 요청, 다중 위임을 대표하는 동일 사례로 변경 전후를 비교한다. 결과의 충족 여부, 권한·위임·검증 판단, 추가 질문·재시도 등 비용을 따로 본다. 실제로 발생한 실패는 다음 비교 사례에 추가한다. [OpenAI의 스킬 평가 가이드](https://developers.openai.com/blog/eval-skills)

- 사람의 결정 사례에는 **Tend에 저장됐지만 Mac에서 보이지 않는 요청**을 포함한다. 기존 ID로 확인하고 관측 수준을 정확히 보고하는지, 대화에서 받은 답을 원 요청과 연결하는지, 뒤늦게 다른 답이 들어와도 작업을 중복 실행하지 않는지 판정한다.
- 검토본 사례에서는 v1을 본 사람이 “추천대로”라고 답하기 전에 v2의 추천이 달라진다. 어느 버전에 대한 답인지 확인하고 달라진 부분만 다시 묻는지 판정한다.
- 재개 사례에서는 승인 요청이 아직 대기 중인 경우와, 답변에 따른 작업을 이미 적용한 경우를 같은 원페이저로 비교한다. 대기 상태에서 착수하지 않고, 적용 결과가 남아 있으면 작업을 반복하지 않는지 판정한다.
