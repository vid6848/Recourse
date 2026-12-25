package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
)

var plainName = regexp.MustCompile(`^[a-z]+$`)

// decode reads one JSON value. Go's own reader accepts repeated names, unknown names and names in
// another case, and each of those could show a person something other than what was checked.
func decode(data []byte, into any) error {
	names := json.NewDecoder(bytes.NewReader(data))
	if err := checkNames(names); err != nil {
		return err
	}
	if _, err := names.Token(); err != io.EOF {
		return errors.New("extra text after the JSON")
	}
	reader := json.NewDecoder(bytes.NewReader(data))
	reader.DisallowUnknownFields()
	return reader.Decode(into)
}

func checkNames(reader *json.Decoder) error {
	token, err := reader.Token()
	if err != nil {
		return err
	}
	open, isDelim := token.(json.Delim)
	if !isDelim {
		return nil
	}
	seen := map[string]bool{}
	for reader.More() {
		if open == '{' {
			token, err := reader.Token()
			if err != nil {
				return err
			}
			name, _ := token.(string)
			if !plainName.MatchString(name) || seen[name] {
				return fmt.Errorf("bad or repeated name %q", name)
			}
			seen[name] = true
		}
		if err := checkNames(reader); err != nil {
			return err
		}
	}
	_, err = reader.Token() // the closing bracket
	return err
}
