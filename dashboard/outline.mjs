// Parse only the supplied buffers. No project configuration, module loading or type checking.
import ts from 'typescript';
import {readFileSync} from 'node:fs';

function outline(path,source){
  const tree=ts.createSourceFile(path,source,ts.ScriptTarget.Latest,true);
  if(tree.parseDiagnostics.length)return null;
  const symbols=[],imports=[];
  function add(kind,node,prefix=''){
    if(node.name&&ts.isIdentifier(node.name)&&symbols.length<41)
      symbols.push([kind,prefix+node.name.text,tree.getLineAndCharacterOfPosition(node.name.getStart(tree)).line+1]);
  }
  for(const node of tree.statements){
    if(ts.isImportDeclaration(node)||ts.isExportDeclaration(node)){
      const spec=node.moduleSpecifier;
      if(spec&&ts.isStringLiteral(spec)&&spec.text.startsWith('.'))imports.push(spec.text);
    }else if(ts.isClassDeclaration(node)){
      add('class',node);
      if(node.name)for(const member of node.members)
        if(ts.isMethodDeclaration(member))add('method',member,node.name.text+'.');
    }else if(ts.isInterfaceDeclaration(node))add('interface',node);
    else if(ts.isTypeAliasDeclaration(node))add('type',node);
    else if(ts.isEnumDeclaration(node))add('enum',node);
    else if(ts.isFunctionDeclaration(node))add('function',node);
    else if(ts.isVariableStatement(node)){
      for(const decl of node.declarationList.declarations){
        if(decl.initializer&&(ts.isArrowFunction(decl.initializer)||ts.isFunctionExpression(decl.initializer)))
          add('function',decl);
      }
    }
  }
  return [symbols,imports.slice(0,256),imports.length>256];
}
const result=Object.create(null);
for(const [path,source] of Object.entries(JSON.parse(readFileSync(0,'utf8')))){
  try{result[path]=outline(path,source);}catch{result[path]=null;}
}
process.stdout.write(JSON.stringify(result));
