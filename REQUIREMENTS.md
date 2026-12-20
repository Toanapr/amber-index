# Amber Index requirements

Amber Index keeps a support assistant up to date with public help articles.
A reader should get a short answer and a link to the instructions they can
follow. An operator should be able to run the import twice without sending
unchanged articles again.

**Current status.** The [follow-up import](docs/phases/09-retrieval.md)
expanded Gemini File Search from 40 articles to 46 in 120 active parts.
A fresh Docker repeat uploaded zero files.
[Offline fixtures](docs/phases/05-delta-sync.md#simulated-changes-and-recovery)
verified edited articles and interrupted replacements. [AI Studio](docs/assistant-demo.png)
answered the demo question using a manual function response. The
[Railway job](docs/phases/06-deployment.md) now refreshes all five sections
daily. The [production log](docs/last-run.log) identifies the deployed
revision, trigger and article counts.

## Scope

Timebox the build to eight focused hours. If time runs out, document what
works, what was cut and any manual steps that remain.

Before building the full import, try the live support bot with a trial account.
Choose one provider, OpenAI or Google Gemini. Verify that its hosted UI can
query a store populated by a Python script. Use the same provider for the demo.

The required scope covers the hosted assistant and the daily import.
The optional chat runs [locally](docs/phases/07.5-chatbot.md) and
[on Railway](docs/phases/10-chat-deployment.md). The [AI Studio demo](#demo-check) remains required.
Multi-provider support and automatic removal of missing articles are out of scope.

## Required behavior

### Article collection and Markdown

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| DOC-01 | Collect at least 30 distinct articles from [the help center](https://support.optisigns.com/). | Count unique article IDs with nonempty bodies. Include the [YouTube guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns) needed for the demo. |
| DOC-02 | Save one complete Markdown file per article. | Two articles with the same title have separate files. Each file contains its title, public article URL and body. |
| DOC-03 | Preserve headings, relative links and code blocks. Remove navigation and ads. | Compare rendered Markdown with the source. Check heading order, link destinations, line breaks and indentation in code. |

### Assistant and indexing

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| AI-01 | Use Python to upload Markdown and attach it to the provider's knowledge base through its API. | An empty store becomes searchable without a manual file upload. Every source article has all its parts indexed. |
| AI-02 | Explain the chunking strategy in the README. Report indexed file and chunk counts. | The log distinguishes completed indexing from attempted uploads. Document the unit counted if the provider hides its internal chunk count. |
| AI-03 | Configure the assistant in OpenAI Playground or Google AI Studio with the exact prompt below. | The selected store is the one populated by the script. An unsupported question gets no invented instructions or citations. |
| AI-04 | Demonstrate a correct, cited answer in the provider UI. | Capture the question, answer and readable source URL together in a screenshot. Follow the [demo check](#demo-check). |

#### System prompt

Copy these five lines verbatim.

```text
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

#### Demo check

In a fresh conversation, ask **“How do I add a YouTube video?”**

1. Verify that the answer takes the reader through **Files/Assets → Apps →
   YouTube**, pasting the video URL and selecting **Save**.
2. Check for at most five bullets and one to three `Article URL:` lines.
   Open the cited [single-video guide](https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns).
   A link to channel or playlist setup alone does not answer the question.
3. Save the screenshot as `docs/assistant-demo.png`. Keep credentials and
   account details out of the frame.

### Daily synchronization

| ID | Requirement | Acceptance check |
| --- | --- | --- |
| RUN-01 | Package the scraper and uploader in `main.py` and a Dockerfile. | A container with a valid `API_KEY` completes one import and exits with code 0. The local setup check alone does not qualify. |
| RUN-02 | Run once per day on a cloud platform. Fetch the source again on each run. | Show the configured schedule and a real cloud execution with its timestamp. Label a manual trigger accurately. |
| RUN-03 | Detect new and changed articles and only upload the delta. | Run the [repeatability checks](#repeatability-checks) in fresh containers using the same store. |
| RUN-04 | Log `added`, `updated` and `skipped` per run. | The reviewer can open the job logs or a sanitized last-run artifact and reconcile the article and indexing counts. |

#### Repeatability checks

Let **N** be the number of eligible articles in a fixed input set. Use test
fixtures to simulate edits. The table shows the expected results.

| Scenario | Added | Updated | Skipped | Expected uploads |
| --- | ---: | ---: | ---: | --- |
| First import into an empty store | N | 0 | 0 | All N articles |
| Same source, new container with empty local storage | 0 | 0 | N | None |
| Add one article and edit one of the original N | 1 | 1 | N − 1 | Only those two articles |
| Run again after both changes succeeded | 0 | 0 | N + 1 | None |

## Project quality checks

These checks guide the implementation. Provider choice, section IDs, token
limits and the exact schedule are [design decisions](ARCHITECTURE.md).

- **Recovery.** Interrupt indexing halfway through an update. Keep the last
  complete version available, report the failure and exit nonzero. A retry
  should finish the missing parts without duplicating completed ones.
- **Credentials.** No key may appear in Git history, the container image,
  logs or screenshots. Blank keys fail normal startup. The local `--check`
  command works without credentials or network access.
- **Automated tests (bonus).** Use fixtures and mocked API responses to cover
  pagination, Markdown conversion, chunk boundaries, repeat imports and
  recovery. The suite must run without live credentials.

## Delivery checklist

- [x] Use a neutral GitHub repository name without `optisigns`, clear commits
      and an [environment template](.env.sample) with empty credentials.
- [x] From a clean clone, build with `docker build -t main.py .` and run
      `docker run --rm -e API_KEY main.py` with the key set in the host
      environment. Verify real ingestion and a second run with zero uploads.
- [x] Keep the README to one page. Include setup, local execution,
      chunking and counting rules, the demo image and a working link to
      cloud logs or the latest sanitized run artifact.
- [x] Check the published evidence from a signed-out session and
      [record the limitations](docs/phases/08-submission.md#limits-of-the-evidence).
