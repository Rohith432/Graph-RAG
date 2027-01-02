# To do

Most useful first.

1. **Test a live provider.** Try one key on a few documents, check the request formats, then measure tokens, cost, answer quality, intent and
   follow-up rewriting. Two Gemini model ids are guesses, and OpenRouter needs model names set.
2. **Follow-up questions and commands without an LLM generalise poorly** (EVALUATION.md, section 3). More varied training messages would help.
   The held-out set has been used, so a new one is needed to measure it.
3. **Have a person check the gold answers**, at least a sample.
4. List questions find few of the expected items, partly because offline extraction misses relationships.
5. Build and run the Docker image.
6. Choose a licence.
7. Test the page with a screen reader and a real phone keyboard.
8. Check the standards in STANDARDS.md against their original texts.
9. Update Pillow when CVE-2026-137940 has a fix (the affected function is not used).
10. Databases made before conversations existed keep old deleted text until `VACUUM` is run once.
