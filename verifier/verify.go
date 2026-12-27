package main

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"sort"
	"strings"
)

const approvalsNeeded = 2

// The remedy each ring may lead to. Nobody else is owed one.
var actions = map[string]string{"harmed": "reconsider", "cannot tell": "specialist", "changed": "", "touched": "", "untouched": "", "not harmed": ""}

type checkpoint struct {
	Log       string `json:"log"`
	Size      uint64 `json:"size"`
	Root      string `json:"root"`
	Signature string `json:"signature"`
}

type item struct {
	Index *uint64  `json:"index"` // a pointer, so that a missing one is not read as 0
	Entry string   `json:"entry"`
	Proof []string `json:"proof"`
}

type evidence struct {
	Case       uint64     `json:"case"`
	Checkpoint checkpoint `json:"checkpoint"`
	Since      *struct {
		Size  uint64   `json:"size"`
		Proof []string `json:"proof"`
	} `json:"since"`
	Events    []item `json:"events"`
	Decisions []item `json:"decisions"`
}

type decision struct {
	Kind   string `json:"kind"`
	Seq    uint64 `json:"seq"`
	Record string `json:"record"`
}

// event holds every field any kind of case event may have.
type event struct {
	Kind    string   `json:"kind"`
	Case    uint64   `json:"case"`
	N       int      `json:"n"`
	By      string   `json:"by"`
	Fault   string   `json:"fault"`
	Exposed int      `json:"exposed"`
	Results []result `json:"results"`
	Owed    []remedy `json:"owed"`
	Other   uint64   `json:"other"`
	Covers  string   `json:"covers"`
	Seq     uint64   `json:"seq"`
	Action  string   `json:"action"`
}

type result struct {
	Seq  uint64
	Ring string
}

type remedy struct {
	Seq    uint64
	Action string
}

func (r *result) UnmarshalJSON(data []byte) error { return pair(data, &r.Seq, &r.Ring) }
func (r *remedy) UnmarshalJSON(data []byte) error { return pair(data, &r.Seq, &r.Action) }

func pair(data []byte, number *uint64, text *string) error {
	parts := []any{number, text}
	if err := decode(data, &parts); err != nil {
		return err
	}
	if len(parts) != 2 || parts[0] == nil || parts[1] == nil {
		return errors.New("expected a number and a word")
	}
	return nil
}

func verify(key string, file, sinceFile []byte) (string, error) {
	var e evidence
	if err := decode(file, &e); err != nil {
		return "", fmt.Errorf("the file cannot be read: %w", err)
	}
	root, err := signed(key, e.Checkpoint)
	if err != nil {
		return "", err
	}
	compared, err := compare(key, e, root, sinceFile)
	if err != nil {
		return "", err
	}
	used := map[uint64]bool{}
	for _, each := range append(append([]item{}, e.Events...), e.Decisions...) {
		proof, err := hashes(each.Proof)
		if err != nil {
			return "", err
		}
		if each.Index == nil {
			return "", errors.New("an entry has no index")
		}
		index := *each.Index
		if used[index] {
			return "", fmt.Errorf("log entry %d is repeated", index)
		}
		used[index] = true
		if !included(leafHash(each.Entry), index, e.Checkpoint.Size, proof, root) {
			return "", fmt.Errorf("entry %d is not in the signed log: %s", index, each.Entry)
		}
	}
	summary, err := story(e)
	if err != nil {
		return "", err
	}
	return summary + compared, nil
}

// signed checks a checkpoint's signature and returns its root.
func signed(key string, c checkpoint) (hash, error) {
	public, err := base64.StdEncoding.DecodeString(key)
	if err != nil || len(public) != ed25519.PublicKeySize {
		return hash{}, errors.New("the public key cannot be read")
	}
	signature, err := base64.StdEncoding.DecodeString(c.Signature)
	text := fmt.Sprintf("recourse log checkpoint\n%s\n%d\n%s\n", c.Log, c.Size, c.Root)
	if err != nil || !ed25519.Verify(public, []byte(text), signature) {
		return hash{}, errors.New("the checkpoint is not signed by this key")
	}
	roots, err := hashes([]string{c.Root})
	if err != nil {
		return hash{}, err
	}
	return roots[0], nil
}

// compare shows that the log still starts with everything in a checkpoint the checker saved earlier.
func compare(key string, e evidence, root hash, sinceFile []byte) (string, error) {
	if sinceFile == nil {
		return "NOT CHECKED: whether the log was rewritten before it was signed. Pass -since with an earlier checkpoint.\n", nil
	}
	var since checkpoint
	if err := decode(sinceFile, &since); err != nil {
		return "", fmt.Errorf("the earlier checkpoint cannot be read: %w", err)
	}
	oldRoot, err := signed(key, since)
	if err != nil {
		return "", fmt.Errorf("earlier checkpoint: %w", err)
	}
	if since.Log != e.Checkpoint.Log {
		return "", errors.New("the earlier checkpoint is from another log")
	}
	if e.Since == nil || e.Since.Size != since.Size {
		return "", errors.New("the file was not exported for this earlier checkpoint")
	}
	proof, err := hashes(e.Since.Proof)
	if err != nil {
		return "", err
	}
	if !extends(since.Size, e.Checkpoint.Size, oldRoot, root, proof) {
		return "", errors.New("the log was rewritten after the earlier checkpoint")
	}
	return fmt.Sprintf("The first %d log entries have not changed since the earlier checkpoint.\n", since.Size), nil
}

// story checks that the entries describe one complete case that followed the rules.
func story(e evidence) (string, error) {
	var opened event
	rings, owed, sent := map[uint64]string{}, map[uint64]string{}, map[uint64]bool{}
	approvers := map[string]map[string]bool{} // list of remedies, then who approved it
	covered := ""
	elsewhere := map[uint64]int{} // another case, then how many people it already repairs
	lastIndex := uint64(0)
	for i, each := range e.Events {
		var ev event
		if err := decode([]byte(each.Entry), &ev); err != nil {
			return "", fmt.Errorf("a case event cannot be read: %w", err)
		}
		if ev.Case != e.Case {
			return "", fmt.Errorf("an event belongs to case %d", ev.Case)
		}
		if ev.N != i+1 || (i > 0 && *each.Index <= lastIndex) {
			return "", fmt.Errorf("event %d is missing or out of order", i+1)
		}
		lastIndex = *each.Index
		if (i == 0) != (ev.Kind == "opened") || (i == len(e.Events)-1) != (ev.Kind == "closed") {
			return "", errors.New("the case does not run from opened to closed")
		}
		switch ev.Kind {
		case "opened":
			opened = ev
		case "replayed":
			for _, r := range ev.Results {
				if _, known := actions[r.Ring]; !known {
					return "", fmt.Errorf("unknown ring %q", r.Ring)
				}
				if _, again := rings[r.Seq]; again {
					return "", fmt.Errorf("decision %d was counted twice", r.Seq)
				}
				rings[r.Seq] = r.Ring
			}
			for _, r := range ev.Owed {
				if _, again := owed[r.Seq]; again {
					return "", fmt.Errorf("decision %d is owed two remedies", r.Seq)
				}
				if r.Action == "" || actions[rings[r.Seq]] != r.Action {
					return "", fmt.Errorf("decision %d should not get the remedy %q", r.Seq, r.Action)
				}
				owed[r.Seq] = r.Action
			}
		case "dropped":
			if covered != "" || ev.Other == 0 || ev.Other == e.Case || len(ev.Owed) == 0 {
				return "", errors.New("people were left to another case in a way the rules do not allow")
			}
			for _, r := range ev.Owed {
				if r.Action == "" || owed[r.Seq] != r.Action {
					return "", fmt.Errorf("decision %d was left to another case but was not owed this", r.Seq)
				}
				delete(owed, r.Seq)
			}
			elsewhere[ev.Other] += len(ev.Owed)
		case "approved":
			if ev.By == "" || ev.By == opened.By {
				return "", errors.New("the person who proposed the case approved it")
			}
			if approvers[ev.Covers] == nil {
				approvers[ev.Covers] = map[string]bool{}
			}
			approvers[ev.Covers][ev.By] = true
		case "sent":
			if covered == "" {
				covered = covers(owed)
			}
			if len(approvers[covered]) < approvalsNeeded {
				return "", fmt.Errorf("a remedy was sent before %d people approved the list", approvalsNeeded)
			}
			if owed[ev.Seq] != ev.Action || ev.Action == "" || sent[ev.Seq] {
				return "", fmt.Errorf("the remedy for decision %d was not owed, or was sent twice", ev.Seq)
			}
			sent[ev.Seq] = true
		case "closed":
		default:
			return "", fmt.Errorf("unknown event %q", ev.Kind)
		}
	}
	if len(e.Events) < 2 {
		return "", errors.New("the case does not run from opened to closed")
	}
	if len(rings) != opened.Exposed {
		return "", fmt.Errorf("%d decisions were exposed but %d were replayed", opened.Exposed, len(rings))
	}
	if len(sent) != len(owed) {
		return "", fmt.Errorf("%d remedies were owed but %d were sent", len(owed), len(sent))
	}
	if err := records(e.Decisions, rings); err != nil {
		return "", err
	}
	return summary(e, opened, rings, owed, approvers[covered], elsewhere), nil
}

// records checks that the file holds the fingerprint of each replayed decision, once, and no others.
func records(items []item, rings map[uint64]string) error {
	seen := map[uint64]bool{}
	for _, each := range items {
		var d decision
		if err := decode([]byte(each.Entry), &d); err != nil {
			return fmt.Errorf("a decision entry cannot be read: %w", err)
		}
		if _, replayed := rings[d.Seq]; d.Kind != "decision" || !replayed || seen[d.Seq] {
			return fmt.Errorf("decision %d does not belong here, or is repeated", d.Seq)
		}
		seen[d.Seq] = true
	}
	if len(seen) != len(rings) {
		return fmt.Errorf("%d decisions were replayed but the file has records for %d", len(rings), len(seen))
	}
	return nil
}

// covers must give the same fingerprint as recourse/log.py: [[1,"reconsider"],[2,"specialist"]]
func covers(owed map[uint64]string) string {
	list := make([]string, 0, len(owed))
	for _, seq := range sorted(owed) {
		list = append(list, fmt.Sprintf("[%d,%s]", seq, quote(owed[seq])))
	}
	sum := sha256.Sum256([]byte("[" + strings.Join(list, ",") + "]"))
	return hex.EncodeToString(sum[:])
}

func summary(e evidence, opened event, rings, owed map[uint64]string, approvers map[string]bool, elsewhere map[uint64]int) string {
	count, remedies := map[string]int{}, map[string]int{}
	for _, ring := range rings {
		count[ring]++
	}
	for _, action := range owed {
		remedies[action]++
	}
	names := []string{}
	for name := range approvers {
		names = append(names, name)
	}
	sort.Strings(names)
	changed := count["harmed"] + count["changed"]
	left := ""
	for _, other := range sorted(elsewhere) {
		left += fmt.Sprintf("Left to case %d, which already repairs them: %d\n", other, elsewhere[other])
	}
	spared := ""
	if count["not harmed"] > 0 {
		spared = fmt.Sprintf("Got the better answer, so not harmed whatever the right value was: %d\n", count["not harmed"])
	}
	return fmt.Sprintf("VERIFIED: case %d, proposed by %s, approved by %s\nFault: %s\n",
		e.Case, quote(opened.By), quote(names), opened.Fault) +
		fmt.Sprintf("Exposed %d, touched %d, changed %d, harmed %d, cannot tell %d\n",
			len(rings), changed+count["touched"], changed, count["harmed"], count["cannot tell"]) + spared +
		fmt.Sprintf("Remedies sent: %d to reconsider, %d to a specialist\n", remedies["reconsider"], remedies["specialist"]) + left
}

func hashes(texts []string) ([]hash, error) {
	list := make([]hash, len(texts))
	for i, text := range texts {
		raw, err := hex.DecodeString(text)
		if err != nil || len(raw) != len(list[i]) {
			return nil, errors.New("a hash cannot be read")
		}
		copy(list[i][:], raw)
	}
	return list, nil
}

func sorted[V any](set map[uint64]V) []uint64 {
	list := make([]uint64, 0, len(set))
	for seq := range set {
		list = append(list, seq)
	}
	sort.Slice(list, func(i, j int) bool { return list[i] < list[j] })
	return list
}
