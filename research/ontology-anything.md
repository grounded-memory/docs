# Ontology Anything 조사 노트

작성: 2027-01-01 (KST). 대상: Threads 글(luvelytomie, https://www.threads.com/share/LLqchnl1T)에서 소개한 "Ontology Anything"과, 그 검증 방식을 engram-ontology에 반영할 수 있는지.

조사 방법: iMac에서 Perplexity 4개를 동시에 돌렸다(병렬 리서치). 주제는 (a) Ontology Anything 저장소, (b) 근거 기반 추출과 출처 표준, (c) 에이전트 기억 시스템의 출처 기록, (d) SHACL로 근거를 요구하는 설계. 4개 모두 결과를 냈다. Perplexity가 인용한 내용은 원본 저장소와 표준 문서를 직접 열어 대조했다. 원본 사본은 `별도 아카이브`에 있다.

## 1. Ontology Anything은 무엇인가

- 저장소: https://github.com/gogoymh/ontology-anything (작성자 표기: Yu, Minhyeong). 확인한 커밋 `cebf3b5` (2026-12-28 21:56 KST). 태그 v0.1.0, v0.2.0.
- 라이선스: Apache-2.0 (LICENSE 파일과 GitHub API 모두 확인). engram-ontology의 코드(Apache-2.0)와 호환된다. 다만 벤치마크 데이터셋은 따로 라이선스가 붙어 있다(Perplexity 보고: CrossRE 주석 GPL-3.0, KLUE-NER·RED-FM CC BY-SA 4.0). `datasets/`를 재배포하려면 따로 확인해야 한다.
- 하는 일: Rust로 만든 CLI·HTTP·gRPC 엔진. 문서, 표, 코드, 이미지, 음성, 영상에서 스키마에 맞춘 개체와 관계를 뽑는다. 입력 형식으로 PDF, DOCX, HWP, HWPX 등이 있다(README "Documents" 행).
- 출력: property_graph(기본 JSON), json_ld, turtle, neo4j_csv, graphml, mermaid, auto_ontology_mcp.

### 검증 방식 (소스 확인)

- README: "A model's fact stays only if Rust finds its quote in the cited source. Anything else goes to `held` with a reason."
- 기본 검증기 이름은 `exact`지만, 글자 그대로 비교하지는 않는다. 공유 매처(`src/pipeline/grounded_v2/verify.rs`)는 "NFC + lowercase + punctuation removal + whitespace collapse"로 정규화한 뒤 찾는다. 정규화한 문자열에서 일치하면 "exact"로 본다. `fuzzy` 검증기는 제한된 편집 거리(4자 이하 0, 5~8자 1, 그 이상 길이/8, 최대 3)를 허용한다.
- 스키마 기반 경로에서는 인용문이 없으면 개체 이름이나 별칭이 원문에 있는 것으로 대신할 수 있다(`schema_driven/mod.rs`의 `.or_else(|| fallback.iter().find_map(|m| locate(text, m)))`). 관계는 "its quote must be in the source and name both ends"를 요구한다.
- 그림, 음성, 영상에서 읽은 사실은 텍스트 대조를 하지 않는다(`verifier.rs`: "Facts read from pictures, audio or video are not text claims and pass through unchanged.").
- 한국어: 분해형 한글(NFD)과 조합형 한글을 같게 보고, 이름 뒤에 붙은 조사도 허용한다(verify.rs 테스트 주석).

### 보류(held)와 사유

- 보류된 사실은 `entities`/`relations`와 분리된 `held` 목록에 들어간다. 필드: kind, type, name, reason, 선택적으로 confidence, provenance, detail (`src/ir/mod.rs` `HeldFact`).
- 사유 9가지(`HeldReason`): evidence_not_found, type_conflict, low_agreement, inferred_only, escalation_cap, schema_violation, chunk_failed, conflict, unresolved_reference.
- 출력 형식별 차이: `held`는 property_graph, json_ld, auto_ontology_mcp에만 들어간다. turtle 직렬화기에는 `held`를 쓰는 코드가 없다(테스트 픽스처의 빈 목록뿐). 손실 보고서에도 "format omits withheld/held candidate facts"라는 문구가 있다.
- 튜닝 경로의 마지막 엄격 검사(`grounded_v14/extract.rs` `enforce_strict_grounding`)는 원문 언급이 없는 개체를 `retain`으로 지운다. 이 자리에서 held 항목을 추가하지는 않는다. 문서의 "nothing is dropped silently"와는 차이가 있다.

### 출처(provenance) 모델

- `Provenance` 구조체: chunk_id, char_start, char_end, 인용문(evidence), verified 플래그, 이미지 영역, 미디어 시간. 문서 위치(`DocLocator`): page(1부터 세는 PDF 쪽), slide, sheet, cell_range, paragraph(DOCX), chapter(EPUB), section, file, line, cell, pointer 등.
- **line은 "1-based line in source code, a chat export, a calendar, a contact file or GPX"** 에만 붙는다. HWP/HWPX는 "Paragraph and the outline heading above it"이고 쪽·줄 번호는 없다(docs/inputs.md).
- 문자 오프셋은 원본 파일이 아니라 변환된 텍스트 기준이다.
- Turtle 출력은 자체 어휘를 쓴다. 접두사 `oa:`를 자기 네임스페이스에 붙여 `oa:evidence`, `oa:locator`, `oa:accepted_by`, `oa:factStatus` 등을 쓴다. 이 `oa:`는 웹 어노테이션의 `http://www.w3.org/ns/oa#`가 아니다. 출력 코드에서 PROV-O 네임스페이스는 찾지 못했다. 정정·철회된 관계는 직접 트리플로 쓰지 않고 `rdf:Statement`로만 내보낸다. 이유는 "RDF reads a triple asserted on its own as current"이다.

### 성능 수치와 단서

- README 상단: Re-DocRED 개체 F1 0.889, KLUE-NER 개체 F1 0.880, Re-DocRED 관계 F1 0.620, 출력 사실 2,757개 중 출처가 뒷받침하지 않는 것 0개.
- README "Known limits": "On 200 held-out documents that no version was tuned on, mean F1 is 0.644, against 0.713 on the 200 above." 튜닝에 쓰지 않은 스키마로 읽으면 "relation F1 drops to 0.27–0.31 and 0.6–1.8% of facts are unsupported."
- docs/benchmarks.md: "Every version above was developed while its test scores were visible, so those scores flatter it." 그리고 "`grounded_v17` is not better than `grounded_v16` held out".
- 다섯 분야 30개 문서는 "gold we wrote ourselves"라고 적혀 있다.
- "unsupported"의 정의: 사람 라벨에 없고 출처도 뒷받침하지 않는 경우. 관계는 두 이름이 세 문장 안에 함께 나오지 않을 때 뒷받침되지 않은 것으로 센다. 따라서 "0 unsupported"가 "0 wrong"을 뜻하지는 않는다.

## 2. 표준과 선행 작업

- PROV-O (https://www.w3.org/TR/prov-o/): `prov:wasQuotedFrom` — "A quotation is the repeat of (some or all of) an entity, such as text or image, by someone who may or may not be its original author. Quotation is a particular case of derivation."
- Web Annotation Data Model (https://www.w3.org/TR/annotation-model/): `oa:TextQuoteSelector`의 `oa:exact`("A copy of the text which is being selected, after normalization"), `oa:prefix`, `oa:suffix`. `oa:TextPositionSelector`는 "The first character in the full text is character position 0"이고 end는 포함하지 않는다. SpecificResource는 `oa:hasSource`와 `oa:hasSelector`로 원본의 일부를 가리킨다.
- 나노출판(https://www.nanopub.org/guidelines/working_draft/): 주장 그래프, 주장의 출처 그래프, 나노출판 자체의 출처 그래프를 하나로 묶는다. "hypotheses, claims, and negative results"도 담을 수 있다.
- LangExtract (google/langextract, Apache-2.0): 추출마다 `char_interval`과 `alignment_status`(match_exact, match_greater, match_lesser, match_fuzzy)를 둔다. Perplexity는 기본값이 부분 일치를 허용한다고 보고했다(`accept_match_lesser: bool = True`). 위치가 붙었다고 인용이 원문과 같다는 보장은 아니다.
- Perplexity 보고: GraphRAG, LlamaIndex(둘 다 MIT)는 청크 단위 출처를 두고, GO-KGC(Apache-2.0)는 NIF와 PROV-O로 트리플의 출처를 기록한다. 이 셋은 내가 직접 열어 확인하지 않았다.

## 3. 에이전트 기억 시스템의 출처와 거부 처리

| 시스템 | 출처 기록 | 반박·거부 처리 | 라이선스 |
|---|---|---|---|
| Graphiti | 에피소드에 원문(`content`), 간선에 에피소드 ID 목록. 문자 오프셋 없음 | `invalid_at`/`expired_at`로 무효 표시, 삭제하지 않음. 사유 필드 없음 | Apache-2.0 |
| Mem0 | 텍스트 해시, 화자, 시각. 이력 표에 old_memory/new_memory | 삭제 이력은 남지만 사유 없음. 근거 없는 기억 제외는 프롬프트 규칙 | Apache-2.0 |
| Letta | V1은 파일 ID, 현재 letta-code는 커밋에 출처를 두라고 안내 | V1 구절 삭제는 영구 삭제 | Apache-2.0 |
| Cognee | 파이프라인·작업·내용 해시, 간선별 청크 근거 | 충돌 노드와 상태(conflicting/current/superseded), 해결 사유 기록 | Apache-2.0 |
| TrustGraph | 문서→쪽→청크→부분그래프를 `prov:wasDerivedFrom`으로 연결, 청크 문자 오프셋 | 온톨로지 위반은 기록 후 건너뜀 | Apache-2.0 |

라이선스는 각 저장소의 LICENSE 또는 pyproject에서 확인했다. 동작 설명은 저장소 코드를 읽은 Perplexity 보고와 내가 확인한 부분을 합친 것이다.

## 4. engram-ontology에 반영한 것

PR: https://github.com/Kairose-master/engram-ontology/pull/8 (브랜치 `feat/evidence-grounding`, 병합하지 않음)

- `eng:EvidenceSegment`: 원사건의 한 구절. `prov:Entity`이자 `oa:SpecificResource`. 출처는 `oa:hasSource` 또는 `prov:wasQuotedFrom`, 구절은 `oa:TextQuoteSelector`/`oa:TextPositionSelector`. 선택적으로 `eng:page`, `eng:line`.
- `eng:hasEvidenceSegment`: 엔그램 → 근거 구절. `prov:wasDerivedFrom`의 하위 속성으로 두지 않았다. 기존 SHACL이 엔그램의 `prov:wasDerivedFrom` 값이 모두 원사건이어야 한다고 요구하기 때문이다.
- `eng:verificationStatus`: verbatim, normalizedMatch, notFound, unchecked.
- `eng:EvidenceCheck`: 대조 활동(prov:Activity).
- `eng:RejectedClaim` + `eng:rejectionReason`: 받아들이지 않은 후보를 사유와 함께 남긴다. 엔그램과 서로소.
- SHACL: 구절은 원사건 하나를 출처로 갖고 선택자가 하나 이상 있어야 한다. 엔그램은 notFound 구절을 근거로 인용할 수 없고, 인용한 구절의 원사건이 자기 `prov:wasDerivedFrom`에 있어야 한다. 거부된 주장은 사유 하나와 테넌트가 있어야 한다. 기존 엔그램에는 구절을 요구하지 않아 하위 호환된다.
- 예제 `examples/evidence-grounding.ttl`(합성), SPARQL 3개, 검사 도구 `python -m engram_ontology check-evidence`.
- 버전 0.1.0 → 0.2.0 (추가만 한 변경).

## 5. Perplexity 보고와 스레드 글에서 바로잡은 점

- 스레드 글의 "원문에서 그 문장이 실제로 찾아질 때만"은 글자 그대로의 일치가 아니다. 기본 대조는 정규화(NFC, 소문자화, 문장부호 제거, 공백 정리) 뒤의 일치이고, 개체는 인용문이 없어도 이름만 원문에 있으면 남을 수 있다.
- 스레드 글의 "몇 쪽, 몇 번째 줄"은 형식에 따라 다르다. 줄 번호는 코드·채팅·캘린더 등에 붙고, PDF는 쪽, DOCX는 문단, HWP/HWPX는 문단과 상위 제목이다.
- 스레드 글의 "성능 수치는 만든 분이 직접 잰 값"이라는 문장을 README에서 그대로 찾지는 못했다. 다만 README와 벤치마크 문서에 자체 작성 정답, 테스트 점수를 보며 개발했다는 점, 홀드아웃에서 점수가 내려간다는 점이 적혀 있다.
- Perplexity (a)는 저장소, 라이선스, 커밋, 사유 목록을 정확히 짚었다. 내가 소스로 확인했다.
- Perplexity (b), (c), (d)의 세부는 일부만 직접 대조했다. 직접 확인하지 않은 항목은 위에 따로 표시했다.
