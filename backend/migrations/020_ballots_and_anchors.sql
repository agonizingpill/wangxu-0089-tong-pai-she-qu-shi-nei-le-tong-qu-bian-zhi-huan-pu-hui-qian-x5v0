CREATE TABLE evaluator_anchors(code text PRIMARY KEY,evaluator_code text NOT NULL,expected text[] NOT NULL,
    observed text[] NOT NULL,CHECK(cardinality(expected)=cardinality(observed)));
CREATE TABLE rehearsal_ballots(rehearsal_code text REFERENCES rehearsals(code),evaluator_code text NOT NULL,
    ranking text[] NOT NULL,received_by text NOT NULL REFERENCES users(username),PRIMARY KEY(rehearsal_code,evaluator_code));
CREATE TABLE rehearsal_rankings(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rehearsal_code text NOT NULL REFERENCES rehearsals(code),ballot_revision integer NOT NULL,
    result jsonb NOT NULL,training_digest text NOT NULL CHECK(length(training_digest)=64),UNIQUE(rehearsal_code,id));
