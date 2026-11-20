# v0.6.2 — Python runtime detection repair

- fixed false Python 3.12 detection from the Windows Python Install Manager
- runtime verification now requires the selected Python to create a marker file
- setup can offer to run `py install 3.12` after explicit confirmation
- virtual-environment creation is verified by checking its Python executable
- incomplete `.venv` recovery instructions are shown instead of continuing

This addresses: `No runtime installed that matches 3.12` followed by
`The system cannot find the path specified`.
