// 화면 이동용 파일 이름 — 윈도우에서 만든 화면을 열면 이동할 때마다 404 가 나던 것 (2026-12-27, scripts/segment-files.mjs)
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

import { flatten } from "../scripts/segment-files.mjs";

function tree(files) {
  const root = mkdtempSync(path.join(tmpdir(), "univus-out-"));
  for (const f of files) {
    mkdirSync(path.dirname(path.join(root, f)), { recursive: true });
    writeFileSync(path.join(root, f), f);
  }
  return root;
}

test("폴더로 만들어진 이동용 파일을 점으로 이은 이름으로 옮긴다", () => {
  const root = tree(["index.html", "settings/sources/index.html", "settings/sources/__next._tree.txt",
    "settings/sources/__next.settings/sources/__PAGE__.txt", "settings/sources/__next.settings/sources.txt",
    "settings/sources/__next.settings.txt", "exams/__next.exams/__PAGE__.txt"]);
  try {
    assert.equal(flatten(root), 3);
    assert.deepEqual(readdirSync(path.join(root, "settings/sources")).sort(),
      ["__next._tree.txt", "__next.settings.sources.__PAGE__.txt", "__next.settings.sources.txt", "__next.settings.txt", "index.html"]);
    assert.equal(readFileSync(path.join(root, "exams/__next.exams.__PAGE__.txt"), "utf8"), "exams/__next.exams/__PAGE__.txt");
    assert.equal(existsSync(path.join(root, "exams/__next.exams")), false);
  } finally {
    rmSync(root, { recursive: true });
  }
});

test("이미 맞는 이름이면(맥에서 만든 것) 아무것도 하지 않는다", () => {
  const root = tree(["exams/index.html", "exams/__next.exams.__PAGE__.txt", "exams/__next._full.txt"]);
  try {
    assert.equal(flatten(root), 0);
    assert.equal(readdirSync(path.join(root, "exams")).length, 3);
  } finally {
    rmSync(root, { recursive: true });
  }
});
