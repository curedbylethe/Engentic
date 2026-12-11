package main

import "golang.org/x/sys/unix"

const setupGetTermios = unix.TIOCGETA
const setupSetTermios = unix.TIOCSETA
