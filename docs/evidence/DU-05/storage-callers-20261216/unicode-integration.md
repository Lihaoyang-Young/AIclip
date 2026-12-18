# Coordinated integration of fixed 67ee8f3

Caller work saved first as 2e05350ba8cd5ec8b81c5e0aaa9267042e9b1ee5.
Authorized local merge of 67ee8f35e29da436a67094d31e7ecf992527cf24
has a single textual conflict: storage's old inline helper was modified by
Unicode repair but extracted by the caller branch.

Resolution is not whole-file ours/theirs. Keep storage's compatibility aliases
to core.filesystem, preserve UTF-16-le + surrogatepass threshold EXACTLY in
windows_io_name, and carry its complete long-relative contract into io_path.
The immutable publish/atomic metadata methods are unchanged by the resolution.
All 17 tests/p3/test_storage_unicode_paths.py cases and original red/green
evidence from 67ee8f3 remain present unchanged at this checkpoint.

Main reports independent re-review pending; this merge does not claim approval.
