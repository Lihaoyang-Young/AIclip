# Reviewer fixture correction, not a product fix

`independent-r2-01`: 72 passed / 2 failed. Both failures happen at
`monkeypatch.chdir(native(root))`, before any storage call:
Windows SetCurrentDirectory rejects this >260 UTF-16-unit working directory
with WinError 206 even though native mkdir succeeded.
This is an unsupported test setup, not a new storage regression.

The original reviewer test source is preserved byte-for-byte as
`test_r2_independent_first.py`, matching the first report's recorded hash.
First raw `.json/.xml/.log` are untouched.

Only the two fixtures' cwd shape is corrected: cwd exactly 240 UTF-16 units,
while `short-name.dat` has a lexical absolute operand of at least 248 units.
The actual assertion remains strong (input identity for short absolute forms,
native conversion for long absolute forms, real write/read, correct metadata/
immutable return and only-target directory state). No product or formal test
was changed, no assertion weakened, no failure removed. The new run uses
`independent-r2-02` and fresh runtime.

This correction does not shorten the original SR-STOR-01 reproduction:
that unchanged external R1 file independently passed at the exact original
238 characters / 288 UTF-16 units / 136-unit component and basetemp 109.
Nor does it shorten the successful 429-unit real relative-path failure tests.
