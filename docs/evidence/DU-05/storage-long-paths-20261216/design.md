# Repair rationale and migration impact

`temporary = target.with_name("." + target.name + ".pending-" + uuid)` lengthens
the path without changing the destination layout. On this Windows host a
perfectly valid target can therefore have an unopenable temporary pathname.
The red tests also reproduce failure when the target/parents themselves exceed
300 characters; merely reducing temporary basenames would not repair that.

The local `_io_path` helper performs lexical absolute conversion only for
Windows I/O that needs the extended namespace. The conservative 248 boundary
also covers directory creation, whose legacy limit is lower than file open's.
Already prefixed inputs are unchanged; UNC and drive paths have separate
prefix forms. Short and POSIX paths retain the previous operands/behavior.

The logical/public Path is not replaced by this adapter. Root containment still
uses the existing resolved paths and `_comparison_path`, not string prefix
checks. Every storage mkdir/open/readback/hash/link-or-replace/stat/unlink is
adapted at its I/O boundary. Existing `cache.hash_file` can receive that Path
without a circular import, dependency, global monkeypatch or public API change.
Immutable publication still relies on hard-link atomicity, never replace.

Validate raw key components before `PurePosixPath` can collapse repeated
slashes or dot components. Existing generated storage keys are already clean;
the only tightened inputs are malformed keys prohibited by the original
clean-relative-path contract. No data/schema/API/target-format migration.

This is NOT a whole-application long-path guarantee. Raw media consumers,
SQLite backup paths, FFmpeg and per-component filesystem limits remain separate
boundaries. Preserve observed failures there and hand them back instead of
silently changing configured roots, widening tests or claiming all R2 failures
fixed. No hostile concurrent filesystem reparenting protection is added.
