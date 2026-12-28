# Tests

They test the `obd` library and the recordings, with
[ELM327-emulator](https://github.com/Ircama/ELM327-emulator) as the adapter and
the car. The connection is real, over TCP, and nothing of pyOBD is mocked.

From the main folder of pyOBD:

```
pip install -r requirements/requirements-tests.txt
pip install --no-deps ELM327-emulator
python -m unittest -b
```

`--no-deps` avoids installing python-OBD, which has the same package name as
the `obd` folder of pyOBD.

They take about 5 minutes, because of the delays of a real adapter. To run only
some of them: `python -m unittest -b tests.test_decoders`.

- `car.py`: the emulated car. A test chooses its answers, for example
  `Car({"0105": "41 05 7B"})`.
- Tests marked with `known_problem` are skipped while they fail, with the number
  of the issue. When it is fixed, they pass, and the mark can be removed.
