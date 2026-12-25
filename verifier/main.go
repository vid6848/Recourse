// Command verifier checks a Recourse evidence file. It shares no code with Recourse.
//
//	verifier -key log.pub [-since earlier.json] evidence.json
//
// The key and the earlier checkpoint must come from somewhere other than the evidence file's sender.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"strings"
)

func main() {
	keyPath := flag.String("key", "", "file with the log's public key")
	sincePath := flag.String("since", "", "checkpoint you saved earlier")
	flag.Parse()
	if *keyPath == "" || flag.NArg() != 1 {
		fmt.Fprintln(os.Stderr, "usage: verifier -key log.pub [-since earlier.json] evidence.json")
		os.Exit(2)
	}
	key, file := read(*keyPath), read(flag.Arg(0))
	var since []byte
	if *sincePath != "" {
		since = read(*sincePath)
	}
	report, err := verify(strings.TrimSpace(string(key)), file, since)
	if err != nil {
		fmt.Println("REJECTED:", err)
		os.Exit(1)
	}
	fmt.Print(report)
}

func read(path string) []byte {
	data, err := os.ReadFile(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	return data
}

func quote(value any) string {
	text, _ := json.Marshal(value)
	return string(text)
}
