package com.crictrader.autologin
import android.app.*
import android.os.Bundle
import android.graphics.Color
import android.view.Gravity
import android.webkit.*
import android.widget.*
import android.text.InputType
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class MainActivity: Activity() {
 private val prefs by lazy { getSharedPreferences("login",0) }
 private val alias="ct_login_key"
 private var web:WebView?=null
 override fun onCreate(savedInstanceState:Bundle?){super.onCreate(savedInstanceState);home()}
 private fun home(){
  val layout=LinearLayout(this).apply{orientation=1;gravity=Gravity.CENTER;setPadding(24,24,24,24);setBackgroundColor(Color.rgb(12,22,38))}
  layout.addView(TextView(this).apply{text="CRICTRADER";textSize=27f;gravity=Gravity.CENTER;setTextColor(Color.WHITE)})
  layout.addView(Button(this).apply{text="PROTRADER LOGIN";setOnClickListener{val u=read("u");val p=read("p");if(u.isNullOrBlank()||p.isNullOrBlank())askCredentials() else launch(u,p)}},LinearLayout.LayoutParams(-1,60).apply{topMargin=28})
  setContentView(layout)
 }
 private fun askCredentials(){
  val box=LinearLayout(this).apply{orientation=1;setPadding(24,8,24,0)}
  val u=EditText(this).apply{hint="ProTrader username";singleLine=true}
  val p=EditText(this).apply{hint="ProTrader password";singleLine=true;inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD}
  box.addView(u);box.addView(p)
  AlertDialog.Builder(this).setTitle("Secure first-time setup").setMessage("Enter credentials once. They are encrypted on this phone.").setView(box).setNegativeButton("Cancel",null).setPositiveButton("Continue"){_,_->if(u.text.isNotBlank()&&p.text.isNotBlank()){save("u",u.text.toString());save("p",p.text.toString());launch(u.text.toString(),p.text.toString())}}.show()
 }
 private fun launch(user:String,pass:String){
  val layout=LinearLayout(this).apply{orientation=1}
  layout.addView(TextView(this).apply{text="Connecting to ProTrader247…";setPadding(12,8,12,8)})
  web=WebView(this).apply{
   settings.javaScriptEnabled=true;settings.domStorageEnabled=true;webChromeClient=WebChromeClient()
   webViewClient=object:WebViewClient(){override fun onPageFinished(v:WebView,url:String?){super.onPageFinished(v,url);if(url?.contains("protrader247.com",true)==true)v.evaluateJavascript(script(user,pass),null)}}
   loadUrl("https://protrader247.com/sport")
  }
  layout.addView(web,LinearLayout.LayoutParams(-1,0,1f));setContentView(layout)
 }
 private fun script(u:String,p:String):String {
  val ju=org.json.JSONObject.quote(u);val jp=org.json.JSONObject.quote(p)
  return """(function(){const U=$ju,P=$jp,K='__ctLogin';if(window[K])return;window[K]=1;const n=e=>((e&&(e.innerText||e.value||e.textContent))||'').trim().toUpperCase(),vis=e=>e&&e.getClientRects().length&&getComputedStyle(e).display!=='none';function run(){let m=[...document.querySelectorAll('.loginModal,.modal.show,[role=dialog],.modal-dialog,form')].find(x=>vis(x)&&x.querySelector('input#username,input[placeholder*="username" i],input[autocomplete=username]')&&x.querySelector('input[type=password]'));if(!m){let b=[...document.querySelectorAll('button,a,[role=button]')].find(x=>vis(x)&&['LOGIN','LOG IN'].includes(n(x)));if(b)b.click();return;}let a=m.querySelector('input#username,input[placeholder*="username" i],input[autocomplete=username],input[type=text]'),b=m.querySelector('input[type=password]');if(!a||!b)return;function set(e,v){let d=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value');if(d&&d.set)d.set.call(e,v);else e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}set(a,U);set(b,P);let s=[...m.querySelectorAll('button,input[type=submit],[role=button],a')].find(x=>vis(x)&&['LOGIN','LOG IN'].includes(n(x)));if(s){s.click();clearInterval(t);}}run();let t=setInterval(()=>{try{run()}catch(e){}},700);setTimeout(()=>clearInterval(t),120000);new MutationObserver(()=>{try{run()}catch(e){}}).observe(document.documentElement,{childList:true,subtree:true});})();"""
 }
 private fun key():SecretKey{val ks=KeyStore.getInstance("AndroidKeyStore").apply{load(null)};(ks.getKey(alias,null) as? SecretKey)?.let{return it};val g=KeyGenerator.getInstance("AES","AndroidKeyStore");g.init(android.security.keystore.KeyGenParameterSpec.Builder(alias,android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or android.security.keystore.KeyProperties.PURPOSE_DECRYPT).setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE).build());return g.generateKey()}
 private fun save(k:String,v:String){val c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,key());prefs.edit().putString(k,Base64.encodeToString(c.iv,0)+":"+Base64.encodeToString(c.doFinal(v.toByteArray()),0)).apply()}
 private fun read(k:String):String?=try{val a=prefs.getString(k,null)!!.split(":");val c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,Base64.decode(a[0],0)));String(c.doFinal(Base64.decode(a[1],0)))}catch(e:Exception){null}
 override fun onBackPressed(){web?.destroy();web=null;home()}
 override fun onDestroy(){web?.destroy();super.onDestroy()}
}
