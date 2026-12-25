package main

import (
	"encoding/json"
	"os"
	"testing"
)

// proofs.json was made by recourse/log.py, so this checks that the two programs agree.
type vectors struct {
	Entries     []string
	Roots       []string
	Inclusion   [][][]string
	Consistency [][][]string
}

func load(t *testing.T) (vectors, []hash) {
	data, err := os.ReadFile("testdata/proofs.json")
	if err != nil {
		t.Fatal(err)
	}
	var v vectors
	if err := json.Unmarshal(data, &v); err != nil {
		t.Fatal(err)
	}
	return v, parsed(t, v.Roots)
}

func parsed(t *testing.T, texts []string) []hash {
	list, err := hashes(texts)
	if err != nil {
		t.Fatal(err)
	}
	return list
}

// spoiled returns copies of a proof with one hash changed, removed or added.
func spoiled(proof []hash) [][]hash {
	list := [][]hash{append(append([]hash{}, proof...), hash{})}
	for i := range proof {
		changed := append([]hash{}, proof...)
		changed[i][0] ^= 1
		list = append(list, changed, append(append([]hash{}, proof[:i]...), proof[i+1:]...))
	}
	return list
}

func TestInclusion(t *testing.T) {
	v, roots := load(t)
	for size := range v.Inclusion {
		for index, texts := range v.Inclusion[size] {
			proof, leaf := parsed(t, texts), leafHash(v.Entries[index])
			for at := range v.Entries {
				got := included(leaf, uint64(at), uint64(size), proof, roots[size])
				if got != (at == index) {
					t.Fatalf("size %d, entry %d claimed at %d: %v", size, index, at, got)
				}
			}
			if included(leafHash("other"), uint64(index), uint64(size), proof, roots[size]) {
				t.Fatalf("size %d, entry %d: accepted another entry", size, index)
			}
			for _, bad := range spoiled(proof) {
				if included(leaf, uint64(index), uint64(size), bad, roots[size]) {
					t.Fatalf("size %d, entry %d: accepted a spoiled proof", size, index)
				}
			}
		}
	}
}

func TestExtends(t *testing.T) {
	v, roots := load(t)
	for size := range v.Consistency {
		for old, texts := range v.Consistency[size] {
			proof := parsed(t, texts)
			if !extends(uint64(old), uint64(size), roots[old], roots[size], proof) {
				t.Fatalf("%d to %d: refused a true proof", old, size)
			}
			wrong := roots[old]
			wrong[0] ^= 1
			if extends(uint64(old), uint64(size), wrong, roots[size], proof) {
				t.Fatalf("%d to %d: accepted another history", old, size)
			}
			for _, bad := range spoiled(proof) {
				if extends(uint64(old), uint64(size), roots[old], roots[size], bad) {
					t.Fatalf("%d to %d: accepted a spoiled proof", old, size)
				}
			}
		}
	}
}

func TestDecodeRefusesAnythingAmbiguous(t *testing.T) {
	good := `{"log":"a","size":1,"root":"b","signature":"c"}`
	if err := decode([]byte(good), &checkpoint{}); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{
		`{"log":"a","size":1,"size":2,"root":"b","signature":"c"}`,
		`{"log":"a","size":1,"Size":2,"root":"b","signature":"c"}`,
		`{"log":"a","size":1,"root":"b","signature":"c","note":"d"}`,
		`{"log":"a","ſize":1,"root":"b","signature":"c"}`,
		good + good, good + "x", good[:20], ``, `{"size":-1}`, `{"size":1.5}`,
	} {
		if decode([]byte(bad), &checkpoint{}) == nil {
			t.Errorf("accepted %s", bad)
		}
	}
	for _, bad := range []string{`[1]`, `[1,"a",2]`, `[null,"a"]`, `["a",1]`, `{}`} {
		if decode([]byte(bad), &result{}) == nil {
			t.Errorf("accepted %s", bad)
		}
	}
}
