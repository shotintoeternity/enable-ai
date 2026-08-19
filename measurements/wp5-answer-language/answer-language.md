# What the model does when it is told to answer in the reader's language

Taken 19 August 2026 on the build machine — `Linux 6.1.0-52-cloud-arm64`, Python 3.11.2, 4
cores — serving the whole 59,585-title archive with `Qwen3-4B-Q4_K_M` attached over
`llama-server`. One question, `why must water be boiled`, asked once per language through
`/ask?q=…&lang=…`, read back off `/ask.json`.

**The plumbing works. The model is the problem.**

| Language | Answered in it | Coherent | Unique-word ratio | Verdict |
|---|---|---|---|---|
| English | yes | yes | — | usable |
| Spanish | yes | yes | — | usable |
| Arabic | yes | yes | — | usable |
| Hindi | yes | grammatically | 0.52 | **fluent and wrong** |
| Urdu | yes | grammatically | 0.49 | **fluent and wrong** |
| Bengali | yes | grammatically | 0.56 | **fluent and wrong** |
| Kiswahili | yes | **no** | **0.12** | **degenerate** |

Kiswahili collapses into a repetition loop — *Mambo ya kusambana na mafanikio ya kusambana, kwa
muda ya kufanana na mafanikio ya kusambana,* repeating to the token limit. It is obviously
broken and a reader would see that it is broken.

Hindi, Urdu and Bengali are worse, because they are not obviously broken. They come back in
fluent, well-formed sentences that say untrue things: the Hindi answer explains that boiling
removes impurities "like soil or **space**", and the Urdu one describes driving off "the sweet
air of microbes". A reader who speaks these languages reads a confident paragraph and has no
way to tell it apart from the Spanish one, which is correct.

**On a hub whose entire premise is that the reader cannot check the claim, fluent and wrong is
the most dangerous output there is.** The label over it says *No book here says this*, which is
true and is not enough.

## What this does not mean

It is not the prompt. English, Spanish and Arabic go through exactly the same code path and the
same instruction, and come back correct — so the language instruction is being followed and the
translation of the interface is not implicated. It is not the retrieval either: this is the
direct pass, which has no passages in front of it.

It is a **4B model at Q4 with weak coverage of these languages**, and the interface currently
offers twelve languages as though they were equivalent.

## What has to be decided

Offering a language in the dropdown is a promise that a hub can answer in it. Four of the
twelve cannot be kept with this model. The options, none of them free:

- **A larger or differently-trained model.** Changes the hardware arithmetic in
  `docs/HARDWARE.md`, and the wait: this 4B already takes ~60 s per answer on four CPU cores.
- **Per-language capability, recorded and enforced.** A hub knows which languages its model can
  be trusted in and says so, rather than offering all twelve. Honest, and it means a reader in
  Kiswahili is told the hub can show them books but not write for them — which is worse than an
  answer and much better than that answer.
- **Books only for the languages the model cannot write.** The retrieval half is language-
  independent and already works; it is the writing that fails.

Nothing here is decided. It is measured, and the row is in `TASKS.md`.
