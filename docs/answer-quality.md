# Answer quality

First test, 1 January 2027, with `python -m evaluation.check_answers`, Google Gemini
`gemini-3.5-flash-lite` and the default settings. It asked 30 of the 72 [search test
questions](search-quality.md) and 20 questions that were meant to have no answer in the documents.

| Measure | Result |
| --- | --- |
| A passage with the known answer was given to the model | 26 of 30 |
| Answered, with at least one verified quote | 26 of 30 |
| A verified quote comes from a passage with the known answer | 23 of 30 |
| Quotes that were found in the cited passage | 39 of 42 |
| Answers in which every sentence has a source | 26 of 26 |
| "Not enough evidence" for questions without an answer | 18 of 20, see below |

All answers were also read by hand, by the author of the software:

- **28 of the 30 answers were right.** Three of them were marked as unreliable, because their quote
  was not found. The warning was a false alarm each time.
- **One answer was wrong.** Asked for the contact person for the Boeing proposal, the model named the
  person who signed another notice. Its quote was verified. This shows the limit of the check: it
  proves that the words are in the document, not that they answer the question. The search had not
  found the right passage.
- **One answer was missing.** The search did not find the passage that says how many airplanes are
  affected, and the app said "not enough evidence", as it should in that case.
- **The app admitted every real gap.** Two of the 20 questions turned out to have an answer in the
  documents, so they were mistakes in the test. For the other 18, the app said that there is not
  enough evidence.

## What was changed afterwards

- A quote now counts when its words are the same, even if the model tidied up punctuation. Numbers
  must still be identical.
- When a quote stands in another passage than the one cited, the citation is corrected.
- The model is told that a person, number or date only counts if the passage says it is the one the
  question asks for.
- The two faulty questions were replaced, and the test now prints every quote it could not find.

**The numbers above are from before these changes.** The test has to run again to show their effect.

## Limits of this test

- 50 questions about three public English documents. One question is 2 to 3 percentage points.
- One model and one run. The same model can answer differently the next time.
- Searching with other wordings has not been measured.
- Resistance against instructions hidden in documents has not been measured with a real model.
