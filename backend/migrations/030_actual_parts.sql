CREATE TABLE actual_voice_parts(rehearsal_code text REFERENCES rehearsals(code),voice text NOT NULL,
    player_ref text NOT NULL,confirmed_by text NOT NULL REFERENCES users(username),part_map jsonb NOT NULL,
    PRIMARY KEY(rehearsal_code,voice),UNIQUE(rehearsal_code,player_ref));
CREATE TABLE printed_rehearsals(rehearsal_code text PRIMARY KEY REFERENCES rehearsals(code),
    edition_code text NOT NULL REFERENCES score_editions(code),ranking_id bigint NOT NULL,
    release_ref text NOT NULL UNIQUE,signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now(),evidence jsonb NOT NULL,
    FOREIGN KEY(rehearsal_code,ranking_id) REFERENCES rehearsal_rankings(rehearsal_code,id));
