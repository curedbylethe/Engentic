//go:build windows

package fsx

import (
	"os"
	"path/filepath"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

// createJunction converts the empty directory at link into a junction to the
// absolute target directory, without administrator rights.
func createJunction(t *testing.T, link, target string) {
	t.Helper()
	if err := os.Mkdir(link, 0o755); err != nil {
		t.Fatal(err)
	}
	namePtr, err := windows.UTF16PtrFromString(link)
	if err != nil {
		t.Fatal(err)
	}
	h, err := windows.CreateFile(namePtr, windows.GENERIC_WRITE, 0, nil, windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer windows.CloseHandle(h)

	subst, err := windows.UTF16FromString(`\??\` + target)
	if err != nil {
		t.Fatal(err)
	}
	printName, err := windows.UTF16FromString(target)
	if err != nil {
		t.Fatal(err)
	}
	// Mirror Go stdlib os_windows_test createMountPoint: PathBuffer holds
	// NUL-terminated UTF-16 names, but the length fields exclude the
	// terminators and ReparseDataLength covers the terminators too.
	// reparseDataBuffer header (8 bytes) + mountPointReparseBuffer (8 bytes)
	// + PathBuffer holding substitute name then print name, UTF-16LE.
	header := 16
	pathBytes := (len(subst) + len(printName)) * 2
	buf := make([]byte, header+pathBytes)
	*(*uint32)(unsafe.Pointer(&buf[0])) = windows.IO_REPARSE_TAG_MOUNT_POINT
	*(*uint16)(unsafe.Pointer(&buf[4])) = uint16(8 + pathBytes)
	off := func(p int) *uint16 { return (*uint16)(unsafe.Pointer(&buf[p])) }
	*off(8) = 0
	*off(10) = uint16((len(subst) - 1) * 2)
	*off(12) = uint16(len(subst) * 2)
	*off(14) = uint16((len(printName) - 1) * 2)
	copy(buf[header:], utf16LE(subst))
	copy(buf[header+len(subst)*2:], utf16LE(printName))

	var returned uint32
	if err := windows.DeviceIoControl(h, windows.FSCTL_SET_REPARSE_POINT,
		&buf[0], uint32(len(buf)), nil, 0, &returned, nil); err != nil {
		t.Fatalf("FSCTL_SET_REPARSE_POINT: %v", err)
	}
}

func utf16LE(s []uint16) []byte {
	b := make([]byte, len(s)*2)
	for i, u := range s {
		b[i*2] = byte(u)
		b[i*2+1] = byte(u >> 8)
	}
	return b
}

func TestProbeJunctionRoundTrip(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "target")
	if err := os.Mkdir(target, 0o755); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(target, "marker.txt")
	if err := os.WriteFile(marker, []byte("via junction"), 0o644); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link")
	createJunction(t, link, target)

	info, err := os.Lstat(link)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("junction Lstat: mode=%v isDir=%v", info.Mode(), info.IsDir())

	got, err := os.Readlink(link)
	if err != nil {
		t.Fatalf("Readlink junction: %v", err)
	}
	t.Logf("junction Readlink = %q (target %q)", got, target)
	if got != target {
		t.Fatalf("Readlink = %q, want %q", got, target)
	}

	data, err := os.ReadFile(filepath.Join(link, "marker.txt"))
	if err != nil {
		t.Fatal(err)
	}
	if string(data) != "via junction" {
		t.Fatalf("content through junction = %q", data)
	}

	if err := os.Remove(link); err != nil {
		t.Fatalf("Remove junction: %v", err)
	}
	if _, err := os.Stat(marker); err != nil {
		t.Fatalf("target must survive junction removal: %v", err)
	}
}

func TestProbeMoveFileExNoReplace(t *testing.T) {
	root := t.TempDir()
	srcFile := filepath.Join(root, "src.txt")
	if err := os.WriteFile(srcFile, []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	dstFile := filepath.Join(root, "dst.txt")
	if err := windows.MoveFileEx(windows.StringToUTF16Ptr(srcFile), windows.StringToUTF16Ptr(dstFile), 0); err != nil {
		t.Fatalf("MoveFileEx file to absent dst: %v", err)
	}
	srcFile2 := filepath.Join(root, "src2.txt")
	if err := os.WriteFile(srcFile2, []byte("y"), 0o644); err != nil {
		t.Fatal(err)
	}
	err := windows.MoveFileEx(windows.StringToUTF16Ptr(srcFile2), windows.StringToUTF16Ptr(dstFile), 0)
	t.Logf("MoveFileEx file onto existing dst err = %v", err)
	if err == nil {
		t.Fatal("MoveFileEx without replace must refuse existing dst")
	}

	srcDir := filepath.Join(root, "srcdir")
	dstDir := filepath.Join(root, "dstdir")
	if err := os.Mkdir(srcDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := windows.MoveFileEx(windows.StringToUTF16Ptr(srcDir), windows.StringToUTF16Ptr(dstDir), 0); err != nil {
		t.Fatalf("MoveFileEx dir to absent dst: %v", err)
	}
	srcDir2 := filepath.Join(root, "srcdir2")
	if err := os.Mkdir(srcDir2, 0o755); err != nil {
		t.Fatal(err)
	}
	err = windows.MoveFileEx(windows.StringToUTF16Ptr(srcDir2), windows.StringToUTF16Ptr(dstDir), 0)
	t.Logf("MoveFileEx dir onto existing dst err = %v", err)
	if err == nil {
		t.Fatal("MoveFileEx without replace must refuse existing dir dst")
	}

	// Case-folded destination must refuse on NTFS.
	srcFile3 := filepath.Join(root, "src3.txt")
	if err := os.WriteFile(srcFile3, []byte("z"), 0o644); err != nil {
		t.Fatal(err)
	}
	caseDst := filepath.Join(root, "DST.TXT")
	err = windows.MoveFileEx(windows.StringToUTF16Ptr(srcFile3), windows.StringToUTF16Ptr(caseDst), 0)
	t.Logf("MoveFileEx onto case-variant dst err = %v", err)
	if err == nil {
		t.Fatal("MoveFileEx must refuse case-variant existing dst on NTFS")
	}
}

type fileIDInfo struct {
	VolumeSerialNumber uint32
	_                  [4]byte // alignment padding to 8 for the GUID
	FileID             [16]byte
}

func TestProbeReparseOpenAndFileID(t *testing.T) {
	root := t.TempDir()
	file := filepath.Join(root, "regular.txt")
	if err := os.WriteFile(file, []byte("data"), 0o644); err != nil {
		t.Fatal(err)
	}
	h, err := windows.CreateFile(windows.StringToUTF16Ptr(file), windows.GENERIC_READ, windows.FILE_SHARE_READ, nil,
		windows.OPEN_EXISTING, windows.FILE_FLAG_OPEN_REPARSE_POINT|windows.FILE_FLAG_BACKUP_SEMANTICS, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer windows.CloseHandle(h)
	var id fileIDInfo
	if err := windows.GetFileInformationByHandleEx(h, windows.FileIdInfo, (*byte)(unsafe.Pointer(&id)), uint32(unsafe.Sizeof(id))); err != nil {
		t.Fatalf("GetFileInformationByHandleEx(FileIdInfo): %v", err)
	}
	t.Logf("file id volume=%d id=%v", id.VolumeSerialNumber, id.FileID)
}

func TestProbeModeMapping(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "private")
	if err := os.Mkdir(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("Mkdir(0700) Perm = %04o mode=%v", info.Mode().Perm(), info.Mode())

	file := filepath.Join(root, "secret.txt")
	if err := os.WriteFile(file, []byte("s"), 0o600); err != nil {
		t.Fatal(err)
	}
	info, err = os.Stat(file)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("WriteFile(0600) Perm = %04o mode=%v", info.Mode().Perm(), info.Mode())
}
