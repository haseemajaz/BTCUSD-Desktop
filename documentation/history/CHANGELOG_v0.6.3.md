# v0.6.3 — Dashboard layout repair

- fixed the Tkinter `pack`/`grid` parent conflict in the three dashboard cards
- card containers are now placed with `grid`; their internal content continues
  to use `pack` without mixing geometry managers in the same parent
- updated the console version label

The risk block shown on very small accounts is intentional and was not removed.