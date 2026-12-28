import { build } from 'esbuild';
import { transformAsync } from '@babel/core';
import linker from '@angular/compiler-cli/linker/babel';
import { readFile, copyFile } from 'node:fs/promises';

await build({
  entryPoints: ['build/main.js'], outfile: 'dist/app.js', bundle: true,
  minify: true, legalComments:'inline', target:'es2022', define: {ngDevMode:'false'},
  plugins: [{
    name:'angular-linker',
    setup(builder) {
      builder.onLoad({filter:/[/\\]@angular[/\\].*\.mjs$/}, async ({path}) => {
        const input = await readFile(path, 'utf8');
        if (!input.includes('ɵɵngDeclare')) return {contents:input};
        const output = await transformAsync(input,{filename:path, babelrc:false, configFile:false, plugins:[linker]});
        return {contents:output.code};
      });
    }
  }]
});
if(!process.argv.includes('--bundle-only')){
  for(const f of ['index.html','styles.css','frame.js']) await copyFile('src/'+f,'dist/'+f);
}
