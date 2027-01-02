# To do

Most useful first.

1. **Test a live provider.** Try one key on a few documents, check the request formats, then measure tokens, cost, answer quality, and whether a
   model's rephrasing helps. Two Gemini model ids are guesses, and OpenRouter needs model names set. This matters most: without a key 45 of 75
   messy questions are still declined (EVALUATION.md, section 4).
2. **Offline answers.** Questions in other words than the source are mostly declined, and wrong answers have become more frequent. Suites B and C
   are now practice data, so measuring a fix needs a new set.
3. Without a key, `auto` searches worse than plain hybrid on suite B. Consider falling back to hybrid when the graph is sparse.
4. **Have a person check the gold answers**, at least a sample, in both sets.
5. Build and run the Docker image.
6. Choose a licence.
7. Test the page with a screen reader and a real phone keyboard.
8. Security and privacy gaps listed in STANDARDS.md: tokens do not expire, any group member can delete the group's documents, no encryption at rest.
9. Standards not yet checked against the original text: see STANDARDS.md.
10. Update Pillow when CVE-2026-137940 has a fix (the affected function is not used).
11. Databases made before conversations existed keep old deleted text until `VACUUM` is run once.
12. Bullet points in PPTX files lose their line breaks when read, which hurts list questions.
