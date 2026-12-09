# Adaptive and Iterative Retrieval for Multi-hop RAG: Evidence Review
**Generation method:** Deterministic fallback from human-approved evidence


## Executive Summary
- [Reported finding] The paper proposes GFM‑RAG, a retrieval‑augmented generation system that uses a query‑dependent graph neural network to perform multi‑hop retrieval in a single step. [1]
- [Reported finding] FAIR‑RAG’s experimental protocol uses the open‑source FlashRAG toolkit and evaluates the system on four benchmark datasets: HotpotQA, 2Wiki‑MultihopQA, MusiQue (multi‑hop QA) and TriviaQA (open‑domain QA). [2]
- [Reported finding] FAIR‑RAG introduces three components—Adaptive Routing, an Iterative Refinement Cycle, and a Structured Evidence Assessment (SEA) module—that together guide query refinement and evidence gathering for multi‑hop QA datasets such as HotpotQA. [3]
- [Reported finding] Multi‑hop late‑fusion approaches exhibit limited depth and lower robustness. [4]

## Research Objective and Scope

Research question: How do retrieval-augmented generation systems use adaptive or iterative retrieval to answer multi-hop questions, and what limitations do the studies report?
Objective: Compare adaptive and iterative retrieval methods for multi-hop question answering, including their mechanisms, reported outcomes, and limitations.
Scope: Use the approved local collection of research abstracts and full-text papers. Focus on empirical or technical studies of RAG, multi-hop retrieval, query refinement, and retrieval limitations. Preserve study-specific datasets and conditions.

## Research Methodology

The approved 5-task plan was researched using human-approved source chunks from the local repository. The evidence cited here uses 3 source papers: 3 full-text PDF extracts and 0 abstract-only records. Quotations were checked against their original chunks, and claims were reviewed by the Critic and researcher.

## Key Findings by Research Task

### task-1: Identify empirical studies that propose adaptive retrieval mechanisms within retrieval‑augmented generation (RAG) systems for multi‑hop question answering.
- [Reported finding] The paper proposes GFM‑RAG, a retrieval‑augmented generation system that uses a query‑dependent graph neural network to perform multi‑hop retrieval in a single step. [1]
- [Reported finding] FAIR‑RAG’s experimental protocol uses the open‑source FlashRAG toolkit and evaluates the system on four benchmark datasets: HotpotQA, 2Wiki‑MultihopQA, MusiQue (multi‑hop QA) and TriviaQA (open‑domain QA). [2]
- [Reported finding] FAIR‑RAG introduces three components—Adaptive Routing, an Iterative Refinement Cycle, and a Structured Evidence Assessment (SEA) module—that together guide query refinement and evidence gathering for multi‑hop QA datasets such as HotpotQA. [3]

### task-2: Collect papers that evaluate iterative retrieval pipelines (multiple retrieval‑reader cycles) in RAG for multi‑hop QA and report quantitative results.
- **Coverage gap:** No human-approved eligible evidence supports this task. It remains unanswered; this gap is not a finding.

### task-3: Extract reported limitations and failure modes of adaptive or iterative retrieval approaches in multi‑hop QA from technical studies.
- [Reported finding] Multi‑hop late‑fusion approaches exhibit limited depth and lower robustness. [4]
- [Reported finding] Multi‑hop late‑fusion approaches incur higher latency and are resource‑intensive. [5]
- [Reported finding] Agent‑orchestrated retrieval designs involve design complexity and require trust assurance. [6]
- **Coverage gap:** Partial coverage: 3 verified findings from 1 distinct sources; the criterion is at least 2 distinct verified sources. The supported portion is reported, and the remainder is unanswered. This gap is not a finding.

### task-4: Compare the benchmark datasets and experimental conditions used to assess adaptive versus iterative retrieval methods in RAG systems.
- [Reported finding] FAIR‑RAG was evaluated on the multi‑hop QA benchmarks HotpotQA, 2WikiMultiHopQA, and MusiQue using a unified experimental setup. [7]
- **Coverage gap:** Partial coverage: 1 verified findings from 1 distinct sources; the criterion is at least 2 distinct verified sources. The supported portion is reported, and the remainder is unanswered. This gap is not a finding.

### task-5: Summarize architectural differences between adaptive and iterative retrieval strategies in RAG, focusing on query reformulation, dynamic retriever selection, and feedback loops.
- **Coverage gap:** No human-approved eligible evidence supports this task. It remains unanswered; this gap is not a finding.

## Agreements and Contradictory Findings
- **Different Context Or Assumptions:** [Reported finding] Both papers present adaptive retrieval mechanisms for multi‑hop QA, but they propose fundamentally different architectures. GFM‑RAG relies on a query‑dependent graph neural network that performs all required hops in a single retrieval step, whereas FAIR‑RAG employs a multi‑stage pipeline consisting of Adaptive Routing, an Iterative Refinement Cycle, and a Structured Evidence Assessment module that iteratively refines queries and gathers evidence across multiple steps. The differing designs lead to distinct retrieval strategies rather than a direct contradiction. [1][3]

## Evidence-backed Conclusions
- No conclusion is supported by the approved evidence.

## Limitations
- [Reported finding] Multi‑hop late‑fusion approaches exhibit limited depth and lower robustness. [4]
- [Reported finding] Multi‑hop late‑fusion approaches incur higher latency and are resource‑intensive. [5]
- [Reported finding] Agent‑orchestrated retrieval designs involve design complexity and require trust assurance. [6]
- **Workflow disclosure:** This report uses 3 human-approved papers from the local repository (3 full-text PDF sources and 0 abstract-only sources); it is not an exhaustive literature search.
- **Workflow disclosure:** task-2: Collect papers that evaluate iterative retrieval pipelines (multiple retrieval‑reader cycles) in RAG for multi‑hop QA and report quantitative results.: no human-approved eligible evidence supports this task; it remains unanswered. This gap is not a finding.
- **Workflow disclosure:** task-3: Extract reported limitations and failure modes of adaptive or iterative retrieval approaches in multi‑hop QA from technical studies.: partial coverage: 3 verified findings from 1 distinct papers; at least 2 are required for sufficient coverage. This gap is not a finding.
- **Workflow disclosure:** task-4: Compare the benchmark datasets and experimental conditions used to assess adaptive versus iterative retrieval methods in RAG systems.: partial coverage: 1 verified findings from 1 distinct papers; at least 2 are required for sufficient coverage. This gap is not a finding.
- **Workflow disclosure:** task-5: Summarize architectural differences between adaptive and iterative retrieval strategies in RAG, focusing on query reformulation, dynamic retriever selection, and feedback loops.: no human-approved eligible evidence supports this task; it remains unanswered. This gap is not a finding.

### Unanswered Research Questions
- What additional evidence is available about Collect papers that evaluate iterative retrieval pipelines (multiple retrieval‑reader cycles) in RAG for multi‑hop QA and report quantitative results.?
- What additional evidence is available about Extract reported limitations and failure modes of adaptive or iterative retrieval approaches in multi‑hop QA from technical studies.?
- What additional evidence is available about Compare the benchmark datasets and experimental conditions used to assess adaptive versus iterative retrieval methods in RAG systems.?
- What additional evidence is available about Summarize architectural differences between adaptive and iterative retrieval strategies in RAG, focusing on query reformulation, dynamic retriever selection, and feedback loops.?

## References
[1] Linhao Luo, Zicheng Zhao, Gholamreza Haffari, Dinh Phung, Chen Gong, Shirui Pan (2025-02-03). GFM-RAG: Graph Foundation Model for Retrieval Augmented Generation. Introduction, pp. 1?2. http://arxiv.org/abs/2502.01113v3 PDF: https://arxiv.org/pdf/2502.01113v3 ? Evidence ID: `dbb2f40c-187f-4eb9-9de8-0d58f8229566`. Supporting quotation: ?We introduce a graph foundation model for retrieval augmented generation (GFM-RAG), powered by a novel query-dependent GNN to enable efficient multi-hop retrieval within a single step.?
[2] Mohammad Aghajani Asl, Majid Asgari-Bidhendi, Behrooz Minaei-Bidgoli (2025-10-25). FAIR-RAG: Faithful Adaptive Iterative Refinement for Retrieval-Augmented Generation. Experimental Setup, pp. 9. http://arxiv.org/abs/2510.22344v1 PDF: https://arxiv.org/pdf/2510.22344v1 ? Evidence ID: `5a4cb834-7566-42f4-bbfd-0a69318de381`. Supporting quotation: ?To rigorously evaluate the performance of FAIR- RAG, we conduct a series of experiments on chal- lenging question-answering benchmarks. Our ex- perimental protocol is built upon the standardized and open-source FlashRAG toolkit, ensuring a fair and reproducible comparison against existing meth- ods. 4.1 Datasets We selected a carefully curated suite of four bench- mark datasets to assess the various capabilities of our framework, with a particular focus on complex, multi-hop reasoning where standard RAG systems often underperform. • Multi-hop QA: We use HotpotQA, 2Wiki- MultihopQA, and MusiQue. These datasets are specifically designed to require reason- ing and synthesizing information across multi- ple documents to arrive at an answer, making them ideal for evaluating our iterative refine- ment and adaptive query generation modules. • Open-Domain QA: We also use TriviaQA, a popular dataset for open-domain question an- swering, to ensure our model maintains strong performance on simpler, fact-based?
[3] Mohammad Aghajani Asl, Majid Asgari-Bidhendi, Behrooz Minaei-Bidgoli (2025-10-25). FAIR-RAG: Faithful Adaptive Iterative Refinement for Retrieval-Augmented Generation. Conclusion, pp. 19?20. http://arxiv.org/abs/2510.22344v1 PDF: https://arxiv.org/pdf/2510.22344v1 ? Evidence ID: `e809b65e-c45a-437b-ac40-d2588b234d83`. Supporting quotation: ?In this paper, we introduced FAIR-RAG, a novel, agentic framework designed to address a key limi- tation of existing Retrieval-Augmented Generation systems: their unreliability in handling complex, multi-hop queries. By architecting an evidence- driven, iterative process, FAIR-RAG advances be- yond the static “retrieve-then-read” paradigm. Our core contributions—Adaptive Routing, the Itera- tive Refinement Cycle, and the analytical gating mechanism of the Structured Evidence Assess- ment (SEA) module—work in synergy to progres- sively build and validate a comprehensive context before generation. The SEA’s ability to systemati- cally deconstruct queries and identify information gaps provides a precise, actionable signal that di- rectly guides the query refinement process. Our extensive experiments demonstrate that FAIR-RAG’s structured approach achieves leading performance among comparable iterative and adap- tive RAG architectures across challenging multi- hop QA datasets like HotpotQA and?
[4] Dean Wampler, Dave Nielson, Alireza Seddighi (2025-11-07). Engineering the RAG Stack: A Comprehensive Review of the Architecture and Trust Frameworks for Retrieval-Augmented Generation Systems. architecture, pp. 18?26. http://arxiv.org/abs/2601.05264v1 PDF: https://arxiv.org/pdf/2601.05264v1 ? Evidence ID: `923be96f-a8ab-4a34-832a-306066a52e69`. Supporting quotation: ?Limited depth; lower robustness Multi-Hop Late Fusion?
[5] Dean Wampler, Dave Nielson, Alireza Seddighi (2025-11-07). Engineering the RAG Stack: A Comprehensive Review of the Architecture and Trust Frameworks for Retrieval-Augmented Generation Systems. architecture, pp. 18?26. http://arxiv.org/abs/2601.05264v1 PDF: https://arxiv.org/pdf/2601.05264v1 ? Evidence ID: `a4bfd2a5-05f6-4ffa-88b7-c44a95c9d280`. Supporting quotation: ?Higher latency; resource intensive?
[6] Dean Wampler, Dave Nielson, Alireza Seddighi (2025-11-07). Engineering the RAG Stack: A Comprehensive Review of the Architecture and Trust Frameworks for Retrieval-Augmented Generation Systems. architecture, pp. 18?26. http://arxiv.org/abs/2601.05264v1 PDF: https://arxiv.org/pdf/2601.05264v1 ? Evidence ID: `97acf5a4-7cfd-43f8-b6ec-427328ea3dce`. Supporting quotation: ?Design complexity; trust assurance needed?
[7] Mohammad Aghajani Asl, Majid Asgari-Bidhendi, Behrooz Minaei-Bidgoli (2025-10-25). FAIR-RAG: Faithful Adaptive Iterative Refinement for Retrieval-Augmented Generation. http://arxiv.org/abs/2510.22344v1 PDF: https://arxiv.org/pdf/2510.22344v1 ? Evidence ID: `c27a93d9-8006-40d5-9be6-039d4c205f0b`. Supporting quotation: ?We conducted experiments on challenging multi-hop QA benchmarks, including HotpotQA, 2WikiMultiHopQA, and MusiQue. In a unified experimental setup, FAIR-RAG significantly outperforms strong baselines.?
