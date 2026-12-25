package main

import (
	"crypto/sha256"
	"math/bits"
)

type hash = [sha256.Size]byte

func leafHash(entry string) hash {
	return sha256.Sum256(append([]byte{0}, entry...))
}

func nodeHash(left, right hash) hash {
	return sha256.Sum256(append(append([]byte{1}, left[:]...), right[:]...))
}

// included follows RFC 9162, section 2.1.3.2.
func included(leaf hash, index, size uint64, proof []hash, root hash) bool {
	if index >= size {
		return false
	}
	at, last, sum := index, size-1, leaf
	for _, next := range proof {
		if last == 0 {
			return false
		}
		if at&1 == 1 || at == last {
			sum = nodeHash(next, sum)
			for at&1 == 0 && at != 0 {
				at, last = at>>1, last>>1
			}
		} else {
			sum = nodeHash(sum, next)
		}
		at, last = at>>1, last>>1
	}
	return last == 0 && sum == root
}

// extends reports whether the later log starts with the whole earlier one. It follows RFC 9162, section 2.1.4.2.
func extends(oldSize, newSize uint64, oldRoot, newRoot hash, proof []hash) bool {
	if oldSize > newSize {
		return false
	}
	if oldSize == 0 {
		return len(proof) == 0 && oldRoot == sha256.Sum256(nil)
	}
	if oldSize == newSize {
		return len(proof) == 0 && oldRoot == newRoot
	}
	if bits.OnesCount64(oldSize) == 1 {
		proof = append([]hash{oldRoot}, proof...)
	}
	if len(proof) == 0 {
		return false
	}
	at, last := oldSize-1, newSize-1
	for at&1 == 1 {
		at, last = at>>1, last>>1
	}
	oldSum, newSum := proof[0], proof[0]
	for _, next := range proof[1:] {
		if last == 0 {
			return false
		}
		if at&1 == 1 || at == last {
			oldSum, newSum = nodeHash(next, oldSum), nodeHash(next, newSum)
			for at&1 == 0 && at != 0 {
				at, last = at>>1, last>>1
			}
		} else {
			newSum = nodeHash(newSum, next)
		}
		at, last = at>>1, last>>1
	}
	return last == 0 && oldSum == oldRoot && newSum == newRoot
}
