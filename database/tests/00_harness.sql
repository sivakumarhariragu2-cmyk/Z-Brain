-- Test harness. Records pass/fail. Raises if any assertion fails at the end
-- of a file only when zbrain_test.finish() is called.

CREATE SCHEMA IF NOT EXISTS zbrain_test;

CREATE TABLE IF NOT EXISTS zbrain_test.results (
    test_name   text PRIMARY KEY,
    passed      boolean NOT NULL,
    detail      text,
    ran_at      timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION zbrain_test.assert(p_ok boolean, p_name text, p_detail text DEFAULT '')
RETURNS void
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO zbrain_test.results (test_name, passed, detail)
    VALUES (p_name, COALESCE(p_ok, false), p_detail)
    ON CONFLICT (test_name) DO UPDATE
        SET passed = EXCLUDED.passed,
            detail = EXCLUDED.detail,
            ran_at = now();

    IF NOT COALESCE(p_ok, false) THEN
        RAISE NOTICE 'FAIL: % — %', p_name, p_detail;
    ELSE
        RAISE NOTICE 'PASS: %', p_name;
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION zbrain_test.finish()
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    v_fail integer;
    v_pass integer;
    r record;
BEGIN
    SELECT count(*) FILTER (WHERE passed), count(*) FILTER (WHERE NOT passed)
      INTO v_pass, v_fail
      FROM zbrain_test.results;

    RAISE NOTICE 'Z-Brain tests: % passed, % failed', v_pass, v_fail;

    IF v_fail > 0 THEN
        FOR r IN SELECT test_name, detail FROM zbrain_test.results WHERE NOT passed ORDER BY test_name
        LOOP
            RAISE NOTICE '  failed: % (% )', r.test_name, r.detail;
        END LOOP;
        RAISE EXCEPTION 'Z-Brain database tests failed (% failures)', v_fail;
    END IF;
END;
$$;
