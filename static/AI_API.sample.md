# AI API 운영 기준

개인용 `AI_API.md`를 만들 때 이 파일을 복사하고, 다음 frontmatter를 문서 맨 위에 추가한다.

```yaml
---
access: doc
triggers: ["Gemini", "Gemini API", "AI API", "무료 쿼터", "Flash-Lite", "모델 라우팅"]
---
```

## 기본 모델

- 메인: `<stable-main-model-id>`
- 무료 쿼터 폴백: `<stable-fallback-model-id>`
- `*-preview`와 `*-latest` 사용 여부를 명시한다.

## 무료 쿼터

Google AI Studio의 프로젝트별 Rate limits 화면을 최종 기준으로 사용한다. 계정 수나 API 키 수를 그대로 곱하지 말고 서로 다른 GCP 프로젝트인지 먼저 확인한다.

| 모델·프로젝트 1개 기준 | RPM | 입력 TPM | RPD | 확인일 |
|---|---:|---:|---:|---|
| `<main-model-id>` | `<RPM>` | `<TPM>` | `<RPD>` | `<YYYY-MM-DD>` |
| `<fallback-model-id>` | `<RPM>` | `<TPM>` | `<RPD>` | `<YYYY-MM-DD>` |

## 라우팅 원칙

1. 프로젝트·모델별 소프트 제한을 실제 한도보다 낮게 설정한다.
2. 분당 제한은 백오프하고 일일 모델 제한은 지정한 안정 모델로 폴백한다.
3. 무료 풀 소진 시 유료 키로 자동 전환하지 않는다.
4. 키 원문은 Vault에서만 관리한다.
5. 무료 티어에 비밀, 개인정보, 미공개 소스를 보내지 않는다.

## 상세 문서

- 프로젝트별 API 키 인벤토리와 적용 상태가 있는 저장소 문서 경로를 기록한다.
- 모델·가격·쿼터의 공식 링크와 마지막 확인일을 기록한다.

