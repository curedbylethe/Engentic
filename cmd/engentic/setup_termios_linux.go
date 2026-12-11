package main

import "golang.org/x/sys/unix"

const setupGetTermios = unix.TCGETS
const setupSetTermios = unix.TCSETS
