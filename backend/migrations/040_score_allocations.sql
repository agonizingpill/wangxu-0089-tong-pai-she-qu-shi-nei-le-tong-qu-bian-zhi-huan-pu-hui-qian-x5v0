-- 同晚多场配谱：物理分谱册按 (版本, 声部) 登记，一本谱同一晚只借给一场
CREATE TABLE part_copies (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    edition_code text NOT NULL REFERENCES score_editions(code),
    voice text NOT NULL,
    copy_ref text NOT NULL UNIQUE,
    UNIQUE (edition_code, voice),
    UNIQUE (id, edition_code, voice)
);

-- 一次提交的配谱单（批次）。accepted 才产生占谱明细；rejected 为整单退回留痕
CREATE TABLE allocation_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_date date NOT NULL,
    status text NOT NULL CHECK (status IN ('accepted', 'rejected')),
    fingerprint char(64) NOT NULL,
    decision jsonb NOT NULL,
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, event_date)
);
-- 同一晚内容完全相同的已接受单据只允许一份，重试凭指纹取回原单
CREATE UNIQUE INDEX allocation_fingerprint_accepted
    ON allocation_batches(event_date, fingerprint) WHERE status = 'accepted';
CREATE INDEX allocation_batches_night ON allocation_batches(event_date);

-- 一场排练借出的一整套谱（一个批次可含多套）；一场排练只配一次
CREATE TABLE allocation_sets (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL,
    event_date date NOT NULL,
    rehearsal_code text NOT NULL UNIQUE REFERENCES rehearsals(code),
    edition_code text NOT NULL REFERENCES score_editions(code),
    FOREIGN KEY (batch_id, event_date) REFERENCES allocation_batches(id, event_date),
    UNIQUE (id, edition_code)
);

-- 套中每个声部占用的物理分谱册
CREATE TABLE allocation_lines (
    set_id bigint NOT NULL REFERENCES allocation_sets(id),
    event_date date NOT NULL,
    rehearsal_code text NOT NULL,
    edition_code text NOT NULL,
    voice text NOT NULL,
    copy_id bigint NOT NULL,
    PRIMARY KEY (set_id, voice),
    FOREIGN KEY (copy_id, edition_code, voice) REFERENCES part_copies(id, edition_code, voice),
    -- 同一本物理谱在同一晚只能出现在一条明细里
    UNIQUE (copy_id, event_date)
);
