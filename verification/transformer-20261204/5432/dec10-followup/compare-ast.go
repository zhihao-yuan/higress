package main

import (
 "bytes"
 "fmt"
 "go/ast"
 "go/parser"
 "go/token"
 "os"
 "reflect"
)

func normalized(path string) string {
 file,err:=parser.ParseFile(token.NewFileSet(),path,nil,0)
 if err!=nil {panic(err)}
 ast.Inspect(file,func(n ast.Node)bool{
  if id,ok:=n.(*ast.Ident);ok {
   switch id.Name {
   case "writeJSONDedupeArray": id.Name="writeJSONDedupeKeyForArray"
   case "writeJSONDedupeObject": id.Name="writeJSONDedupeKeyForObject"
   }
  }
  return true
 })
 var out bytes.Buffer
 filter:=func(name string,value reflect.Value)bool{
  return name!="Obj"&&name!="Scope"&&name!="Unresolved"&&value.Type()!=reflect.TypeOf(token.Pos(0))
 }
 if err:=ast.Fprint(&out,nil,file,filter);err!=nil {panic(err)}
 return out.String()
}
func main(){
 if normalized(os.Args[1])!=normalized(os.Args[2]) {panic("AST differs beyond function names")}
 fmt.Println("AST matches after renaming the two helper functions and excluding comments and positions")
}
