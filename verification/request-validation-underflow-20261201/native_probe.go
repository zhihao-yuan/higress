// Copyright (c) 2022 Alibaba Group Holding Ltd.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//      http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package main
import("bytes";"encoding/json";"errors";"fmt";"io";"math";"math/big";"strconv";"time";"runtime";"sort")
func decodeJSON(body []byte) (interface{}, error) {
	decoder := json.NewDecoder(bytes.NewReader(body))
	decoder.UseNumber()
	var document interface{}
	if err := decoder.Decode(&document); err != nil {
		return nil, err
	}
	var trailing interface{}
	if err := decoder.Decode(&trailing); err != io.EOF {
		if err == nil {
			return nil, fmt.Errorf("multiple JSON values in request body")
		}
		return nil, err
	}
	return normalizeJSONNumbers(document)
}

func normalizeJSONNumbers(value interface{}) (interface{}, error) {
	switch typed := value.(type) {
	case json.Number:
		return normalizeJSONNumber(typed)
	case []interface{}:
		for i, item := range typed {
			normalized, err := normalizeJSONNumbers(item)
			if err != nil {
				return nil, err
			}
			typed[i] = normalized
		}
	case map[string]interface{}:
		for key, item := range typed {
			normalized, err := normalizeJSONNumbers(item)
			if err != nil {
				return nil, err
			}
			typed[key] = normalized
		}
	}
	return value, nil
}

func normalizeJSONNumber(number json.Number) (json.Number, error) {
	literal := number.String()
	// Overflowing literals are rejected; underflow to zero is accepted, matching
	// the float64 semantics of the previous decoding path.
	value, err := strconv.ParseFloat(literal, 64)
	if errors.Is(err, strconv.ErrRange) {
		if value == 0 {
			return json.Number("0"), nil
		}
		return "", fmt.Errorf("JSON number overflows float64")
	}
	if err != nil {
		return "", fmt.Errorf("invalid JSON number")
	}
	rational, ok := new(big.Rat).SetString(literal)
	if !ok {
		return "", fmt.Errorf("invalid JSON number")
	}
	if rational.IsInt() {
		return json.Number(rational.Num().String()), nil
	}
	// Numeric literals are normalized to their float64 value when the exact literal
	// cannot be represented as an integer or finite decimal within float64 semantics;
	// this matches the previous decoding path's semantics.
	if _, exact := rational.Float64(); !exact && math.Abs(value) < 0x1p-1022 {
		return json.Number(strconv.FormatFloat(value, 'g', -1, 64)), nil
	}
	return number, nil
}

func main(){
 rows:=[]map[string]interface{}{}
 for _,literal:=range []string{"0","1e-400","1e-10000","1e-100000","1e-1000000"}{
  body:=[]byte("{\"value\":"+literal+"}");samples:=[]int64{};runtime.GC();var before,after runtime.MemStats;runtime.ReadMemStats(&before)
  for i:=0;i<5;i++{start:=time.Now();value,err:=decodeJSON(body);samples=append(samples,time.Since(start).Nanoseconds());if err!=nil{panic(err)};if value.(map[string]interface{})["value"].(json.Number).String()!="0"{panic(value)}}
  runtime.ReadMemStats(&after);sort.Slice(samples,func(i,j int)bool{return samples[i]<samples[j]});rows=append(rows,map[string]interface{}{"literal":literal,"median_ns":samples[2],"samples_ns":samples,"allocated_bytes_per_call":(after.TotalAlloc-before.TotalAlloc)/5,"normalized_value":"0"})
 }
 out,_:=json.MarshalIndent(rows,"","  ");fmt.Println(string(out))
}
