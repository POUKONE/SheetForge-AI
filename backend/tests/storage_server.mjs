// Runs docs/supabase_storage.sql in a real PostgreSQL (PGlite), behind the same address as
// Supabase's data API, with its three roles. For tests only: nothing is kept.
//   npm install --no-save @electric-sql/pglite      (in any folder)
//   node backend/tests/storage_server.mjs 8030 <that folder>
import {createServer} from "node:http"
import {readFileSync} from "node:fs"
import {join} from "node:path"
import {pathToFileURL} from "node:url"

const [port="8030",folder="."]=process.argv.slice(2)
const {PGlite}=await import(pathToFileURL(join(folder,"node_modules/@electric-sql/pglite/dist/index.js")).href)
const sql=readFileSync(new URL("../../docs/supabase_storage.sql",import.meta.url),"utf8")
const db=new PGlite()
await db.exec("create role anon; create role authenticated; create role service_role bypassrls;")
await db.exec("create schema auth; create table auth.users (id uuid primary key, email text, email_confirmed_at timestamptz)")
await db.exec(sql)
await db.exec(sql)  // It must be possible to run it twice.
const roles={sb_secret_test:"service_role",sb_publishable_test:"anon"}

createServer(async (req,res)=>{
  let body=""
  for await (const part of req) body+=part
  const send=(code,data)=>{res.writeHead(code,{"Content-Type":"application/json"});res.end(JSON.stringify(data))}
  if (req.url==="/reset") {
    await db.exec("truncate sheetforge.apps,sheetforge.ai_calls,sheetforge.uses,auth.users")
    return send(200,true)
  }
  if (req.url==="/accounts") {
    await db.exec("truncate auth.users")
    for (const [id,email,confirmed] of JSON.parse(body))
      await db.query("insert into auth.users values ($1,$2,case when $3::boolean then now() end)",[id,email,confirmed])
    return send(200,true)
  }
  const name=req.url.match(/^\/rest\/v1\/rpc\/(\w+)$/)?.[1]
  const role=roles[req.headers.apikey]
  if (!role) return send(401,null)
  const args=Object.entries(JSON.parse(body||"{}"))
  if (!name||args.some(([k])=>!/^\w+$/.test(k))) return send(404,null)
  try {
    const result=await db.transaction(async tx=>{
      await tx.exec(`set local role ${role}`)
      return tx.query(`select to_json(public.${name}(${args.map(([k],i)=>`${k} => $${i+1}`).join(",")})) as r`,args.map(([,v])=>v))
    })
    send(200,result.rows[0].r)
  } catch (error) {
    send({"42501":403,"42883":404}[error.code]??500,{code:error.code,message:error.message})
  }
}).listen(Number(port),"127.0.0.1",()=>console.log("ready"))
