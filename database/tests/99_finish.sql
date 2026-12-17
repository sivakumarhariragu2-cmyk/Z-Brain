SELECT zbrain_test.finish();

SELECT test_name, passed, detail, ran_at
FROM zbrain_test.results
ORDER BY passed, test_name;
