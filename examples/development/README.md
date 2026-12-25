# A two-stage OpenCode delivery

These two files were exported from an accepted AIDC follow-up mission. The first request asked for a public command-line calculator that adds two signed integers. The second asked for subtraction and independent QA coverage. The software agent modified the existing script. The QA agent used that version to write eleven tests.

## Try it locally

Run from the root of the AIDC checkout with Python 3.11 or newer.

```bash
python3 examples/development/add.py -5 8
python3 examples/development/add.py --subtract 8 5
python3 -m unittest discover -s examples/development -v
```

Both commands return 3. The tests deliberately trigger invalid-input messages on stderr. Look for eleven tests and a final OK.

## Request another feature

1. Run `./local dashboard --workspace`. Create a local project with just `add.py` and `test_add.py` from this folder.
2. Enter this development request and choose **Send to manager**.

   > Preserve addition and subtraction. Extend add.py to support --multiply A B. Keep test_add.py unchanged. Have QA write new in-process unittest cases in test_multiply.py after the implementation.

3. [Review and run the plan](../../README.md#build-your-first-application). Only approve sharing the two public inputs. The command-line preview takes one argument per line. Enter `--multiply`, `-7` and `3` on separate lines. Expect `-21`.
4. Choose the new QA output and run its tests. To check for regressions before acceptance on another run, use **Manual setup** and attach the existing trusted suite to the implementation.

A fresh model run may produce a different design. The included files preserve the original outputs.
