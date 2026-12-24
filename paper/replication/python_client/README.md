# The Python client against a server of version 1.3.0

Two scripts behind part S1.2.4 of Additional file 1, and what they printed (`what_they_printed.txt`).

- `scope_of_the_client.py` tries the calls of the client that the part lists, each once, and says
  which run and which are refused.
- `the_typed_summary.py` puts the request of part S1.2.2 to the server twice, as a plain request
  and through the typed call of the client, and prints what each shows of Guardian's answer.

Each takes the address of a running server, with the prefix `/api/v1`, and is run once in an
environment with the client of PyPI (version 0.4.0) and once with the client of the repository
(version 1.3.0, which went to PyPI on 24 December 2026, after the scripts were run):

    python -m venv published && ./published/bin/pip install "stickforstats[cli]==0.4.0" numpy
    python -m venv ours && ./ours/bin/pip install "./sdk/python[cli]" numpy
    ./published/bin/python paper/replication/python_client/scope_of_the_client.py http://localhost:8000/api/v1
    ./ours/bin/python paper/replication/python_client/scope_of_the_client.py http://localhost:8000/api/v1

The examples of parts S1.2.2 and S1.2.3 themselves are executed by a test of the backend
(`backend/tests/test_additional_file_1_the_example_and_the_tests.py`), through the test client.
