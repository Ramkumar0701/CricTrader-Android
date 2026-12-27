import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, RefreshControl, SafeAreaView, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import * as SecureStore from 'expo-secure-store';
import * as Notifications from 'expo-notifications';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';
import { WebView } from 'react-native-webview';
import { buildPhoneOrderScript } from './phoneOrderExecutor';

const API_BASE = process.env.EXPO_PUBLIC_API_BASE_URL?.replace(/\/$/, '') ?? '';
const PROTRADER_SOURCE = { uri: 'https://protrader247.com/sport' };
const PROTRADER_DESKTOP_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const PROTRADER_VIEWPORT_SCRIPT = `(function(){var content='width=1440, height=950, initial-scale=1, maximum-scale=1';var apply=function(){var root=document.head||document.documentElement;if(!root)return;var meta=document.querySelector('meta[name=viewport]');if(!meta){meta=document.createElement('meta');meta.name='viewport';root.appendChild(meta)}if(meta.content!==content)meta.content=content};apply();if(!window.__ctViewportObserver&&document.documentElement){window.__ctViewportObserver=new MutationObserver(apply);window.__ctViewportObserver.observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['content']})}})();true;`;
const C = { bg: '#07111f', panel: '#101c2d', panel2: '#15243a', line: '#24364e', text: '#f3f6fc', muted: '#91a2bb', green: '#37d39a', blue: '#66a8ff', amber: '#f6bd60', red: '#ff727b' };
type Page = 'Home' | 'Scheduled' | 'Trades' | 'Errors' | 'Logs' | 'Settings' | 'ProTrader';
type Sport = 'cricket' | 'tennis';
type Match = { match_key: string; teams: string; category?: string; status?: string; odds?: unknown[]; sport?: Sport; match_start?: string; source_url?: string; over_number?: number; innings?: string; entry_team?: string; entry_min_odds?: number; entry_max_odds?: number; exit_odds?: number; stake?: number; enabled?: boolean; strategy_saved?: boolean; crex_team1?: string; crex_team2?: string; progress?: Record<string, any> };
type Trade = { id: number; match_key: string; teams: string; status: string; entry_team?: string; entry_odds?: number; exit_odds?: number; stake?: number; profit_loss?: number; entry_time?: string; exit_time?: string; notes?: string };
type Snapshot = { matches: Match[]; scheduled: Match[]; active: Trade[]; completed: Trade[]; errors: { title: string; detail: string; time?: string }[]; monitoring: Record<string, { launch_ready?: boolean; status?: string; message?: string; diagnostic?: string; current_innings?: number | null; current_over?: number | null }>; progress: Record<string, Record<string, any>>; monitor_logs?: string[]; monitor_logs_by_key?: Record<string, string[]> };
type Draft = { innings: string; over_number: string; entry_team: string; entry_min_odds: string; entry_max_odds: string; exit_odds: string; stake: string; crex_team1: string; crex_team2: string };
const EMPTY: Snapshot = { matches: [], scheduled: [], active: [], completed: [], errors: [], monitoring: {}, progress: {} };
const DEFAULT_DRAFT: Draft = { innings: 'Second Innings', over_number: '16', entry_team: 'Favorites', entry_min_odds: '1.03', entry_max_odds: '1.03', exit_odds: '1.03', stake: '100', crex_team1: '', crex_team2: '' };

async function getJson<T>(path: string): Promise<T> {
  if (!API_BASE) throw new Error('Set EXPO_PUBLIC_API_BASE_URL in .env to connect to the Flask API.');
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`API returned ${response.status}`);
    return await response.json() as T;
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error(`Backend timed out at ${API_BASE}. Confirm the phone can reach the laptop over Wi-Fi.`);
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

function splitTeams(label: string) {
  return label.split(/\s+(?:v\s*\/\s*s|vs?\.?)\s+/i).map(x => x.trim()).filter(Boolean);
}
function hasOdds(match: Match) {
  return Array.isArray(match.odds) && match.odds.some(value => Number.isFinite(Number(value)) && Number(value) > 1);
}

function buildPhoneLoginScript(credentialsJson: string) {
  return `(function(){
    try {
      var initialAuthenticated=!!window.__ctProTraderAuthenticated;
      if(window.__ctPhoneLoginTimer)clearInterval(window.__ctPhoneLoginTimer);
      var credentials=${credentialsJson}, attempts=0, submittedAt=0, lastSubmit=0, submitAttempts=0, maxSubmitAttempts=3, reported=false, triggerClicked=false, triggerAttempts=0, scriptStartedAt=Date.now(), lastTriggerClick=0, initialSigninCount=0, modalSeen=false, modalGoneAt=0;
      var norm=function(s){return String(s||'').replace(/\\s+/g,' ').trim().toLowerCase()};
      var visible=function(e){return !!(e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&getComputedStyle(e).display!=='none'&&Number(getComputedStyle(e).opacity||1)>0)};
      var post=function(type,data){try{window.ReactNativeWebView.postMessage(JSON.stringify({type:type,data:data||{}}))}catch(e){}};
      if(location.href==='about:blank')return false;
      post('login_script_started',{url:location.href,readyState:document.readyState});
      var text=function(e){return String(e&&(e.innerText||e.textContent)||'').trim()};
      var errors=function(){return Array.from(document.querySelectorAll('[role=alert],.error,.errorMessage,.validation-summary-errors,.text-danger,.invalid-feedback,.toast-error')).filter(visible).map(text).filter(Boolean).slice(0,4)};
      var signinResourceCount=function(){try{return performance.getEntriesByType('resource').filter(function(r){return /\\/auth\\/signin/i.test(String(r.name||''))}).length}catch(e){return 0}};
      initialSigninCount=signinResourceCount();
      var dismissPopup=function(){var selectors=['.modal-dialog button.closeBTN[aria-label=Close]','.modal-dialog button.closeBTN','.modal-dialog button[aria-label=Close]','.modal-dialog .closeBTN','app-announcement-model button.closeBTN','#bonusEnableTheme button.closeBTN','app-announcement-model button[aria-label=Close]','#bonusEnableTheme button[aria-label=Close]'];for(var s=0;s<selectors.length;s++){var found=Array.from(document.querySelectorAll(selectors[s])).find(visible);if(!found)continue;var box=found.closest('.modal-dialog,.modal.show,[role=dialog],app-announcement-model,#bonusEnableTheme');if(box&&box.querySelector('input[type=password]')&&/welcome back|forgot username|forgot password/i.test(text(box)))continue;found.click();post('login_popup_closed',{selector:selectors[s]});return true}var boxes=Array.from(document.querySelectorAll('.modal-dialog,.modal.show,.modal[style*=display],[role=dialog],.modal-content,app-announcement-model,#bonusEnableTheme,[class*=announcement i],[class*=promotion i],[class*=popup i]')).filter(visible);for(var b=0;b<Math.min(boxes.length,20);b++){var panel=boxes[b];if(panel.querySelector('input[type=password]')&&/welcome back|forgot username|forgot password/i.test(text(panel)))continue;var close=Array.from(panel.querySelectorAll('button.close,.closeBTN,button[aria-label*=close i],[data-dismiss=modal],button')).filter(visible).find(function(e){return /close|got it|^ok$|skip|maybe later/i.test(text(e))});if(close){close.click();post('login_popup_closed',{label:text(close)});return true}}return false};
      var findLoginTrigger=function(){
        var notInModal=function(e){return !e.closest('.loginModal,[role=dialog]')};
        var exact=Array.from(document.querySelectorAll('button.logInCol,a.logInCol,[class*=logInCol]')).find(function(e){return visible(e)&&!e.disabled&&notInModal(e)});
        if(exact)return exact;
        var ctrl=Array.from(document.querySelectorAll('button,a,[role=button],[onclick],[class*=login i]')).find(function(e){
          if(!visible(e)||e.disabled||!notInModal(e))return false;
          var label=norm(text(e)),aria=norm(e.getAttribute('aria-label')),title=norm(e.getAttribute('title'));
          return label==='login'||label==='log in'||aria==='login'||aria==='log in'||title==='login'||title==='log in';
        });
        if(ctrl)return ctrl;
        return Array.from(document.querySelectorAll('div,span,li')).find(function(e){
          if(!visible(e)||!notInModal(e))return false;
          var label=norm(text(e));
          return (label==='login'||label==='log in')&&e.children.length<=4;
        })||null;
      };
      var findLoginModal=function(){
        var modal=Array.from(document.querySelectorAll('.loginModal')).find(function(e){
          var u=e.querySelector('input#username,input[placeholder*=username i],input[autocomplete=username],input[type=email],input[type=text]');
          var p=e.querySelector('input[type=password],input[placeholder*=password i]');
          var title=(e.innerText||'').toLowerCase();
          return visible(e)&&u&&p&&visible(u)&&visible(p)&&/welcome back|forgot username|forgot password/.test(title);
        });
        if(modal)return modal;
        var password=Array.from(document.querySelectorAll('input[type=password]')).find(visible);
        if(!password)return null;
        for(var ancestor=password;ancestor&&ancestor!==document.body;ancestor=ancestor.parentElement){
          var hasUser=ancestor.querySelector('input#username,input[placeholder*=username i],input[autocomplete=username],input[type=email],input[type=text]');
          var submitControl=Array.from(ancestor.querySelectorAll('button.btn-light,button[type=submit],input[type=submit],button,[role=button]')).find(function(e){return visible(e)&&/(log\\s*in|login|sign\\s*in)/i.test(text(e)||e.value||'')});
          if(visible(ancestor)&&hasUser&&visible(hasUser)&&submitControl)return ancestor;
        }
        return null;
      };
      var authenticatedSignal=function(hasModal,loginTrigger,visiblePassword){
        var explicit=Array.from(document.querySelectorAll('a,button,[aria-label]')).some(function(e){
          return visible(e)&&/log ?out|logout|my account/i.test(text(e)+' '+String(e.getAttribute('aria-label')||''));
        });
        if(explicit)return 'account/logout control visible';
        var userNorm=norm(credentials.username);
        if(!loginTrigger&&userNorm.length>=3){
          var userShown=Array.from(document.querySelectorAll('header a,header button,nav a,nav button,a,button,[role=button],[class*=user i],[class*=profile i],[class*=account i]')).some(function(e){
            if(!visible(e))return false;
            var t=norm(text(e));
            return t.length>0&&t.length<=64&&(t===userNorm||t.includes(userNorm));
          });
          if(userShown)return 'username visible in header';
        }
        var bodyText=String((document.body&&document.body.innerText)||'');
        var hasExp=/\\bEXP\\s*:?\\s*[0-9]+(?:[.,][0-9]+)?\\b/i.test(bodyText);
        var hasEditStakes=/\\bEDIT\\s+STAKES\\b/i.test(bodyText);
        var hasBalance=/\\b(?:CI|INR|BAL|USD|EUR|GBP)\\s*:?\\s*[0-9]+(?:[.,][0-9]+)?\\b/i.test(bodyText)||/₹\\s*[0-9]+(?:[.,][0-9]+)?/.test(bodyText);
        if(!loginTrigger&&hasExp&&(hasEditStakes||hasBalance))return 'EXP and account controls visible';
        if(!loginTrigger&&hasEditStakes&&hasBalance)return 'EDIT STAKES and balance visible';
        if(hasModal)return null;
        if(submittedAt&&modalSeen&&!visiblePassword&&!loginTrigger){
          if(!modalGoneAt)modalGoneAt=Date.now();
          if(Date.now()-modalGoneAt>=1000)return 'login modal closed after submit';
        }else{
          modalGoneAt=0;
        }
        if(initialAuthenticated&&!loginTrigger&&!visiblePassword&&Date.now()-scriptStartedAt>=1500)return 'existing authenticated session';
        return null;
      };
      var markLoginReady=function(reason){if(reported)return;reported=true;window.__ctProTraderAuthenticated=true;clearInterval(timer);window.__ctDismissProTraderPopups=dismissPopup;if(window.__ctPopupWatcher)clearInterval(window.__ctPopupWatcher);window.__ctPopupWatcher=setInterval(function(){try{dismissPopup()}catch(e){}},1000);post('PHONE_LOGIN_READY',{reason:reason||'authenticated'})};
      var finishError=function(reason){if(window.__ctProTraderAuthenticated){markLoginReady('authenticated before error');return}if(reported)return;reported=true;clearInterval(timer);post('login_error',{message:reason,url:location.href,viewport:window.innerWidth+'x'+window.innerHeight,documentReadyState:document.readyState,loginModalCount:document.querySelectorAll('.loginModal').length,visibleLoginModalCount:Array.from(document.querySelectorAll('.loginModal')).filter(visible).length,usernameField:!!document.querySelector('input#username,input[placeholder*=username i],input[autocomplete=username]'),passwordField:!!document.querySelector('input[type=password]'),visibleUsernameField:Array.from(document.querySelectorAll('input#username,input[placeholder*=username i],input[autocomplete=username],input[type=email],input[type=text]')).some(visible),visiblePasswordField:Array.from(document.querySelectorAll('input[type=password]')).some(visible),triggerClicked:triggerClicked,triggerAttempts:triggerAttempts,submitAttempts:submitAttempts,signinRequestsObserved:signinResourceCount()-initialSigninCount,loginTriggers:Array.from(document.querySelectorAll('button.logInCol,a.logInCol,[class*=logInCol]')).map(function(e){return {text:text(e),className:String(e.className||''),visible:visible(e)}}).slice(0,6),popupCloseButtons:Array.from(document.querySelectorAll('.modal-dialog .closeBTN,app-announcement-model .closeBTN,#bonusEnableTheme .closeBTN')).map(function(e){return {text:text(e),visible:visible(e)}}).slice(0,8),visibleControls:Array.from(document.querySelectorAll('button,a,[role=button],[onclick],[class*=login i]')).filter(visible).slice(0,35).map(function(e){return {tag:e.tagName,text:text(e).slice(0,80),className:typeof e.className==='string'?e.className:'',aria:e.getAttribute('aria-label'),title:e.getAttribute('title')}}),visibleErrors:errors()})};
      var setValue=function(el,value){
        if(el.hasAttribute('readonly')||el.readOnly){el.removeAttribute('readonly');el.readOnly=false;}
        el.focus();
        var proto=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,desc=Object.getOwnPropertyDescriptor(proto,'value');
        if(desc&&desc.set)desc.set.call(el,value);else el.value=value;
        el.dispatchEvent(new Event('input',{bubbles:true}));
        el.dispatchEvent(new Event('change',{bubbles:true}));
        el.dispatchEvent(new KeyboardEvent('keyup',{bubbles:true}));
        el.dispatchEvent(new Event('blur',{bubbles:true}));
      };
      var timer=window.__ctPhoneLoginTimer=setInterval(function(){
        try{
          attempts++;
          var visibleErrors=errors(), errorText=visibleErrors.join(' | ');
          var modal=findLoginModal();
          if(modal)modalSeen=true;
          var password=Array.from(document.querySelectorAll('input[type=password]')).find(visible);
          var trigger=findLoginTrigger();
          if(!submittedAt&&(modal||trigger)){initialAuthenticated=false;window.__ctProTraderAuthenticated=false;}
          var authReason=authenticatedSignal(Boolean(modal),trigger,password);
          if(authReason){markLoginReady(authReason);return}
          if(submittedAt&&/invalid|incorrect|wrong password|credentials|unable to login|login failed|sign in failed|user not found|blocked/i.test(errorText)){finishError('ProTrader rejected the login: '+errorText);return}
          if(!modal){
            if(dismissPopup())return;
            var clickDue=triggerAttempts===0?Date.now()-scriptStartedAt>=1800:triggerAttempts<5&&Date.now()-lastTriggerClick>=2200;
            if(trigger&&document.readyState==='complete'&&clickDue){var target=trigger.matches('button,a,[role=button],[onclick]')?trigger:trigger.querySelector('button,a,[role=button],[onclick]')||trigger;var rect=target.getBoundingClientRect(),mouse={bubbles:true,cancelable:true,view:window,clientX:rect.left+rect.width/2,clientY:rect.top+rect.height/2,button:0};target.focus();try{target.dispatchEvent(new PointerEvent('pointerdown',{...mouse,pointerId:1,pointerType:'mouse',isPrimary:true}))}catch(e){}target.dispatchEvent(new MouseEvent('mousedown',mouse));try{target.dispatchEvent(new PointerEvent('pointerup',{...mouse,pointerId:1,pointerType:'mouse',isPrimary:true}))}catch(e){}target.dispatchEvent(new MouseEvent('mouseup',mouse));target.click();triggerClicked=true;triggerAttempts++;lastTriggerClick=Date.now();post('login_trigger_clicked',{attempt:triggerAttempts,className:String(trigger.className||''),targetClass:String(target.className||''),tag:target.tagName,label:text(target)||text(trigger),x:Math.round(rect.x),y:Math.round(rect.y),width:Math.round(rect.width),height:Math.round(rect.height)});}
            if(submittedAt&&Date.now()-submittedAt>25000){finishError('ProTrader login was submitted but session confirmation timed out.');return}
            if(attempts>80&&!triggerAttempts&&!submittedAt)finishError('Could not find a visible ProTrader login trigger or authenticated account header.');
            if(triggerAttempts>=5&&Date.now()-lastTriggerClick>2500&&!submittedAt){if(!/\\/sport\\/?$/i.test(location.pathname)){var next='https://protrader247.com/sport';clearInterval(timer);post('login_route_fallback',{from:location.href,to:next});return}finishError('Retried the header Login control five times on the /sport route, but no login modal opened.');}
            return;
          }
          var signinSent=signinResourceCount()>initialSigninCount;
          if(submitAttempts>=1&&signinSent){
            dismissPopup();
            if(Date.now()-submittedAt>25000)finishError('Login sign-in request was sent, but the login modal remained open.');
            return;
          }
          var user=modal.querySelector('input#username,input[name*=user i],input[placeholder*=username i],input[autocomplete=username],input[type=email],input[type=text]');
          password=modal.querySelector('input[type=password]');
          if(!user||!password){if(attempts>80)finishError('Login form appeared but username/password fields were not found.');return}
          if(submitAttempts===0||(!signinSent&&Date.now()-lastSubmit>10000)){
            setValue(user,credentials.username);
            setValue(password,credentials.password);
            if(user.value!==credentials.username||password.value!==credentials.password){
              if(attempts>80)finishError('Could not populate ProTrader username/password fields.');
              return;
            }
            var findSubmit=function(root){return Array.from(root.querySelectorAll('button.btn-light,button[type=submit],input[type=submit],button.logInBtn,button,[role=button],input[type=button]')).find(function(e){return visible(e)&&!e.disabled&&/(log\\s*in|login|sign\\s*in)/i.test(text(e)||e.value||'')})};
            var button=findSubmit(modal)||findSubmit(document);
            if(!button){if(attempts>80)finishError('Login form found but its submit button was not found.');return}
            if(submitAttempts<maxSubmitAttempts){
              submitAttempts++;
              lastSubmit=Date.now();
              if(!submittedAt)submittedAt=lastSubmit;
              post('login_submitting',{attempt:submitAttempts});
              button.click();
            }else{
              finishError('No sign-in request completed after '+maxSubmitAttempts+' login submit attempts.');
            }
          }
          if(attempts>110)finishError('ProTrader login did not complete within 55 seconds.');
        }catch(e){finishError('Phone login script exception: '+String(e&&e.message||e))}
      },500);
      return true;
    }catch(e){try{window.ReactNativeWebView.postMessage(JSON.stringify({type:'login_error',data:{message:'Could not start login script: '+String(e&&e.message||e)}}))}catch(_){}return false}
  })();true;`;
}

export default function App() {
  const [page, setPage] = useState<Page>('Home');
  const [sport, setSport] = useState<Sport>('cricket');
  const [feed, setFeed] = useState<'inplay' | 'upcoming'>('inplay');
  const [tradeTab, setTradeTab] = useState<'active' | 'completed'>('active');
  const [snapshot, setSnapshot] = useState<Snapshot>(EMPTY);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [updated, setUpdated] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Match | null>(null);
  const [draft, setDraft] = useState<Draft>(DEFAULT_DRAFT);
  const [defaultDraft, setDefaultDraft] = useState<Draft>(DEFAULT_DRAFT);
  const [proTraderUsername, setProTraderUsername] = useState('');
  const [proTraderPassword, setProTraderPassword] = useState('');
  const [credentialsSaved, setCredentialsSaved] = useState(false);
  const [credentialPrompted, setCredentialPrompted] = useState(false);
  const [browserScript, setBrowserScript] = useState('');
  const [browserStatus, setBrowserStatus] = useState('Ready to open ProTrader on this phone.');
  const [deviceMatch, setDeviceMatch] = useState<Match | null>(null);
  const [phoneEntryConfirmed, setPhoneEntryConfirmed] = useState(false);
  const [startedDeviceMatches, setStartedDeviceMatches] = useState<string[]>([]);
  const [completedLocalKeys, setCompletedLocalKeys] = useState<string[]>([]);
  const [localCompletedTrades, setLocalCompletedTrades] = useState<(Trade & { completedAt: number })[]>([]);
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>({});
  const [expandedLogs, setExpandedLogs] = useState<Record<string, boolean>>({});
  const [editingDefaults, setEditingDefaults] = useState(false);
  const [editingCredentials, setEditingCredentials] = useState(false);
  const [activityLogs, setActivityLogs] = useState<{ time: string; ts: number; text: string; error?: boolean; matchKey?: string }[]>([]);
  const [hiddenLogKeys, setHiddenLogKeys] = useState<string[]>([]);
  const webView = useRef<WebView<any>>(null);
  const loadedOrderPage = useRef('');
  const loginRouteRetryPending = useRef(false);
  const phoneAuthenticated = useRef(false);
  const lastMonitorStatus = useRef<Record<string, string>>({});
  const log = (text: string, isError = false, matchKey?: string) => setActivityLogs(rows => {
    const next = [{ time: new Date().toLocaleTimeString(), ts: Date.now(), text, error: isError, matchKey }, ...rows.filter(r => Date.now() - r.ts < 86400000)].slice(0, 200);
    void SecureStore.setItemAsync('logs.device.local', JSON.stringify(next));
    return next;
  });

  useEffect(() => {
    void Promise.all([SecureStore.getItemAsync('protrader.username'), SecureStore.getItemAsync('protrader.password')]).then(([username, password]) => {
      setProTraderUsername(username ?? ''); setProTraderPassword(password ?? ''); setCredentialsSaved(Boolean(username && password));
    }).catch(() => Alert.alert('Secure storage unavailable', 'Update or reinstall the app before saving ProTrader credentials.'));
    void SecureStore.getItemAsync('logs.device.local').then(raw => {
      if (!raw) return;
      const valid = (JSON.parse(raw) as { time: string; ts: number; text: string; error?: boolean; matchKey?: string }[]).filter(r => Date.now() - (r.ts || 0) < 86400000);
      setActivityLogs(valid);
      void SecureStore.setItemAsync('logs.device.local', JSON.stringify(valid));
    }).catch(() => undefined);
  }, []);
  useEffect(() => {
    void SecureStore.getItemAsync('strategy.defaults').then(raw => { if (raw) setDefaultDraft(current => ({ ...current, ...JSON.parse(raw) })); }).catch(() => log('Could not load saved strategy defaults.', true));
    void SecureStore.getItemAsync('trades.completed.local').then(raw => {
      if (!raw) return;
      const valid = (JSON.parse(raw) as (Trade & { completedAt: number })[]).filter(t => Date.now() - (t.completedAt || 0) < 86400000);
      setLocalCompletedTrades(valid);
      setCompletedLocalKeys(valid.map(t => t.match_key));
      void SecureStore.setItemAsync('trades.completed.local', JSON.stringify(valid));
    }).catch(() => undefined);
    void SecureStore.getItemAsync('logs.device.local').then(raw => {
      if (!raw) return;
      const valid = (JSON.parse(raw) as { time: string; ts: number; text: string; error?: boolean; matchKey?: string }[]).filter(r => Date.now() - (r.ts || 0) < 86400000);
      setActivityLogs(valid);
      void SecureStore.setItemAsync('logs.device.local', JSON.stringify(valid));
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (phoneAuthenticated.current && snapshot.scheduled.length === 0 && !deviceMatch) {
      phoneAuthenticated.current = false;
      setStartedDeviceMatches([]);
      webView.current?.injectJavaScript(`(function(){try{window.__ctProTraderAuthenticated=false;if(window.__ctPhoneLoginTimer)clearInterval(window.__ctPhoneLoginTimer);localStorage.clear();sessionStorage.clear();location.href='https://protrader247.com/sport';}catch(e){}})();true;`);
      setBrowserStatus('No scheduled matches; logged out of ProTrader.');
    }
  }, [snapshot.scheduled.length, deviceMatch]);

  useEffect(() => {
    let pushToken = '';
    void (async () => {
      try {
        await Notifications.setNotificationChannelAsync('crictrader-urgent', {
          name: 'CricTrader Urgent Alerts',
          importance: Notifications.AndroidImportance.MAX,
          sound: 'default',
          vibrationPattern: [0, 500, 300, 500],
          enableVibrate: true,
        });
        const { status } = await Notifications.requestPermissionsAsync();
        if (status === 'granted') {
          const tok = await Notifications.getExpoPushTokenAsync();
          pushToken = tok.data || '';
        }
      } catch {}
    })();
    const sendBeat = () => {
      if (!API_BASE) return;
      void fetch(`${API_BASE}/device/heartbeat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ push_token: pushToken }),
      }).catch(() => undefined);
    };
    sendBeat();
    const beatTimer = setInterval(sendBeat, 15000);
    return () => clearInterval(beatTimer);
  }, []);

  useEffect(() => {
    if (!deviceMatch) return;
    void activateKeepAwakeAsync('crictrader-phone-trade');
    return () => { void deactivateKeepAwake('crictrader-phone-trade'); };
  }, [deviceMatch]);

  const saveCredentials = async () => {
    const username = proTraderUsername.trim();
    if (!username || !proTraderPassword) { Alert.alert('Credentials required', 'Enter both your ProTrader username and password.'); return; }
    try {
      await SecureStore.setItemAsync('protrader.username', username);
      await SecureStore.setItemAsync('protrader.password', proTraderPassword);
      setCredentialsSaved(true);
      setCredentialPrompted(false);
      setEditingCredentials(false);
      phoneAuthenticated.current = false;
      Alert.alert('Saved on this phone', 'Credentials are encrypted in Android secure storage.');
    } catch { Alert.alert('Could not save', 'Android secure storage did not accept these credentials.'); }
  };
  const clearCredentials = async () => {
    await SecureStore.deleteItemAsync('protrader.username'); await SecureStore.deleteItemAsync('protrader.password');
    phoneAuthenticated.current = false;
    setProTraderUsername(''); setProTraderPassword(''); setCredentialsSaved(false);
  };
  const openProTrader = async (match?: Match) => {
    const [username, password] = await Promise.all([SecureStore.getItemAsync('protrader.username'), SecureStore.getItemAsync('protrader.password')]);
    if (!username || !password) { Alert.alert('Credentials required', 'Save your ProTrader credentials in Settings first.'); return; }
    const payload = JSON.stringify({ username, password });
    let phoneProgress: Record<string, any> = {};
    if (match) {
      phoneProgress = { ...(match.progress || {}), ...(snapshot.progress[match.match_key] || {}) };
      try { const local = await SecureStore.getItemAsync(`trade.progress.${match.match_key}`); if (local) phoneProgress = { ...phoneProgress, ...JSON.parse(local) }; } catch { /* server progress remains available */ }
      if (phoneProgress.exit_taken) { setBrowserStatus(`${match.teams} already has a confirmed phone exit.`); return; }
    }
    setDeviceMatch(match ? { ...match, progress: phoneProgress } : null);
    setPhoneEntryConfirmed(Boolean(phoneProgress.entry_taken));
    setPage('ProTrader');
    loadedOrderPage.current = '';
    loginRouteRetryPending.current = false;
    if (phoneAuthenticated.current && match) {
      setBrowserScript('');
      log(`Already logged in. Opening ${match.teams}...`, false, match.match_key);
      setBrowserStatus(`Already logged in. Opening ${match.teams}…`);
      webView.current?.injectJavaScript(`window.__ctPhoneOrderRunner=false;if(/\\/event-detail\\//i.test(location.pathname)){location.href='https://protrader247.com/sport';}true;`);
      setTimeout(() => {
        if (loadedOrderPage.current !== match.match_key) {
          loadedOrderPage.current = match.match_key;
          webView.current?.injectJavaScript(buildPhoneOrderScript({ ...match, progress: phoneProgress }, API_BASE));
        }
      }, 1500);
      return;
    }
    const loginScript = buildPhoneLoginScript(payload);
    setBrowserScript(loginScript); setTimeout(() => webView.current?.injectJavaScript(loginScript), 500);
    setBrowserStatus('Opening ProTrader in the phone app…');
  };

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError('');
    try {
      const data = await getJson<Snapshot>(`/dashboard?sport=${sport}`);
      setSnapshot(data);
      setUpdated(new Date().toLocaleTimeString());
      for (const m of data.scheduled || []) {
        const mon = data.monitoring?.[m.match_key];
        if (!mon?.status || !mon.launch_ready) continue;
        const sig = `satisfied|${m.match_key}`;
        if (lastMonitorStatus.current[m.match_key] !== sig) {
          lastMonitorStatus.current[m.match_key] = sig;
          log(`Entry monitoring satisfied for ${m.teams}. Going to login...`, false, m.match_key);
        }
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not reach backend'); }
    finally { if (!silent) setLoading(false); }
  }, [sport]);
  useEffect(() => { void refresh(); const timer = setInterval(() => void refresh(true), 10000); return () => clearInterval(timer); }, [refresh]);

  useEffect(() => {
    const candidate = snapshot.scheduled.find(m => m.enabled && m.strategy_saved && snapshot.monitoring?.[m.match_key]?.launch_ready && !snapshot.progress?.[m.match_key]?.exit_taken && !startedDeviceMatches.includes(m.match_key));
    if (!candidate) return;
    void Promise.all([SecureStore.getItemAsync('protrader.username'), SecureStore.getItemAsync('protrader.password')]).then(([username, password]) => {
      if (!username || !password) { setBrowserStatus('Monitoring trigger ready. Add ProTrader credentials in Settings to start phone execution.'); if (!credentialPrompted) { setCredentialPrompted(true); setPage('Settings'); Alert.alert('ProTrader credentials needed', 'Save your ProTrader username and password in Settings. The phone will open ProTrader when the monitoring trigger is ready.'); } return; }
      setStartedDeviceMatches(previous => previous.includes(candidate.match_key) ? previous : [...previous, candidate.match_key]);
      void openProTrader({ ...candidate, progress: snapshot.progress?.[candidate.match_key] || {} });
    }).catch(() => setBrowserStatus('Could not read phone secure storage.'));
  }, [snapshot, startedDeviceMatches, credentialPrompted]);

  useEffect(() => {
    if (phoneAuthenticated.current && snapshot.scheduled.length === 0 && !deviceMatch) {
      phoneAuthenticated.current = false;
      setStartedDeviceMatches([]);
      webView.current?.injectJavaScript(`(function(){try{window.__ctProTraderAuthenticated=false;if(window.__ctPhoneLoginTimer)clearInterval(window.__ctPhoneLoginTimer);localStorage.clear();sessionStorage.clear();location.href='https://protrader247.com/sport';}catch(e){}})();true;`);
      setBrowserStatus('No scheduled matches; logged out of ProTrader.');
    }
  }, [snapshot.scheduled.length, deviceMatch]);

  useEffect(() => {
    let pushToken = '';
    void (async () => {
      try {
        await Notifications.setNotificationChannelAsync('crictrader-urgent', {
          name: 'CricTrader Urgent Alerts',
          importance: Notifications.AndroidImportance.MAX,
          sound: 'default',
          vibrationPattern: [0, 500, 300, 500],
          enableVibrate: true,
        });
        const { status } = await Notifications.requestPermissionsAsync();
        if (status === 'granted') {
          const tok = await Notifications.getExpoPushTokenAsync();
          pushToken = tok.data || '';
        }
      } catch {}
    })();
    const sendBeat = () => {
      if (!API_BASE) return;
      void fetch(`${API_BASE}/device/heartbeat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ push_token: pushToken }),
      }).catch(() => undefined);
    };
    sendBeat();
    const beatTimer = setInterval(sendBeat, 15000);
    return () => clearInterval(beatTimer);
  }, []);

  useEffect(() => {
    if (!deviceMatch) return;
    const stillScheduled = snapshot.scheduled.find(m => m.match_key === deviceMatch.match_key);
    const progress = snapshot.progress?.[deviceMatch.match_key] || deviceMatch.progress || {};
    if ((!stillScheduled || !stillScheduled.enabled) && !progress.entry_taken) {
      webView.current?.injectJavaScript('window.__ctCancelEntry=true;true;');
      setBrowserStatus('Phone entry monitoring stopped because this schedule was disabled.');
      log('Entry monitoring stopped because the schedule was disabled.');
      setDeviceMatch(null);
      setStartedDeviceMatches(previous => previous.filter(key => key !== deviceMatch.match_key));
    }
  }, [deviceMatch, snapshot]);

  const command = async (path: string, method: string, body?: unknown): Promise<boolean> => {
    if (!API_BASE) { Alert.alert('Backend not connected', 'Set the Flask API URL in .env first.'); return false; }
    setBusy(true);
    try {
      const response = await fetch(`${API_BASE}${path}`, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
      if (!response.ok) {
        let message = `API returned ${response.status}`;
        try { message = (await response.json()).message || message; } catch { /* empty response */ }
        throw new Error(message);
      }
      if (method === 'POST' && path === '/matches/scheduled' && body && typeof body === 'object' && 'match_keys' in body) {
        const keys = (body as { match_keys: string[] }).match_keys;
        await Promise.all(keys.map(key => SecureStore.deleteItemAsync(`trade.progress.${key}`)));
      }
      if (method === 'DELETE' && path.startsWith('/matches/')) {
        const key = decodeURIComponent(path.slice('/matches/'.length));
        await SecureStore.deleteItemAsync(`trade.progress.${key}`);
        setStartedDeviceMatches(prev => prev.filter(k => k !== key));
        delete lastMonitorStatus.current[key];
      }
      await refresh();
      return true;
    } catch (e) { Alert.alert('Action failed', e instanceof Error ? e.message : 'Request failed'); return false; }
    finally { setBusy(false); }
  };

  const handlePhoneBrowserMessage = async (message: string, loginReason?: string) => {
    if (message === 'LOGIN_SUBMITTING') { setBrowserStatus('Submitting ProTrader login on this phone…'); log('ProTrader login button clicked.'); return; }
    if (message === 'PHONE_LOGIN_READY') {
      phoneAuthenticated.current = true;
      loginRouteRetryPending.current = false;
      log(deviceMatch ? `Login successful. Going to take entry for ${deviceMatch.teams}...` : `Login successful${loginReason ? ` (${loginReason})` : ''}.`, false, deviceMatch?.match_key);
      setBrowserScript('');
      webView.current?.injectJavaScript('if(window.__ctPhoneLoginTimer)clearInterval(window.__ctPhoneLoginTimer);true;');
      if (deviceMatch?.source_url) {
        const url = deviceMatch.source_url;
        if (!/^https:\/\/(?:[^/]+\.)?protrader247\.com\/(?:[^?#]*\/)?event-detail\//i.test(url)) {
          setBrowserStatus('Phone login succeeded, but the scheduled match has no verified ProTrader event URL.'); return;
        }
        setBrowserStatus(`Phone login ready. Opening ${deviceMatch.teams}…`);
        webView.current?.injectJavaScript(`location.href=${JSON.stringify(url)};true;`);
      } else if (deviceMatch) {
        loadedOrderPage.current = '';
        setBrowserStatus(`Phone login ready. Finding ${deviceMatch.teams} in the ProTrader list…`);
        webView.current?.injectJavaScript(buildPhoneOrderScript({ ...deviceMatch, progress: snapshot.progress?.[deviceMatch.match_key] || deviceMatch.progress || {} }, API_BASE));
      } else setBrowserStatus(`ProTrader login confirmed in the phone browser${loginReason ? ` (${loginReason})` : ''}.`);
      return;
    }
    if (message === 'PHONE_LOGIN_FAILED') { setBrowserStatus('ProTrader login was not confirmed. Check credentials, CAPTCHA, or site response.'); log('ProTrader login not confirmed; inspect credentials/site response.', true); return; }
    try {
      const event = JSON.parse(message);
      if (event?.type === 'PHONE_LOGIN_READY') { await handlePhoneBrowserMessage('PHONE_LOGIN_READY', event.data?.reason); }
      else if (event?.type === 'login_script_started') { setBrowserStatus(`Login script running on ${event.data?.url || 'ProTrader'} (${event.data?.readyState || '?'})…`); }
      else if (event?.type === 'login_submitting') { const text = `Login submit clicked (attempt ${event.data?.attempt ?? 1}).`; setBrowserStatus(text); log(text); }
      else if (event?.type === 'login_route_fallback') { const url = String(event.data?.to || 'https://protrader247.com/sport'); const detail = `Login modal not found at root; retrying on ${url}.`; setBrowserStatus(detail); log(detail); loginRouteRetryPending.current = true; webView.current?.injectJavaScript(`location.href=${JSON.stringify(url)};true;`); }
      else if (event?.type === 'login_popup_closed') { const detail = `Closed ProTrader announcement popup · ${event.data?.selector || event.data?.label || 'close control'}`; setBrowserStatus(detail); log(detail); }
      else if (event?.type === 'login_trigger_clicked') { const detail = `ProTrader header Login click ${event.data?.attempt || 1}/5 · ${event.data?.className || 'no class'} → ${event.data?.tag || '?'} ${event.data?.targetClass || ''} · ${event.data?.label || 'no visible text'} · ${event.data?.width}x${event.data?.height} at ${event.data?.x},${event.data?.y}`; setBrowserStatus(detail); log(detail); }
      else if (event?.type === 'login_error') {
        if (phoneAuthenticated.current) {
          log('Ignored a stale login-trigger error after this phone session was already authenticated.');
          webView.current?.injectJavaScript('window.__ctProTraderAuthenticated=true;if(window.__ctPhoneLoginTimer)clearInterval(window.__ctPhoneLoginTimer);if(window.__ctDismissProTraderPopups)window.__ctDismissProTraderPopups();true;');
          return;
        }
        setBrowserScript('');
        loginRouteRetryPending.current = false;
        const data = event.data || {};
        const detail = [data.message, data.url && `URL ${data.url}`, data.viewport && `viewport ${data.viewport}`, `login modal ${data.visibleLoginModalCount ?? 0}/${data.loginModalCount ?? 0} visible`, `trigger clicked: ${data.triggerClicked ? 'yes' : 'no'}`, `submits: ${data.submitAttempts ?? 0}`, `signin reqs: ${data.signinRequestsObserved ?? 0}`, `username field ${data.usernameField ? 'found' : 'missing'} (${data.visibleUsernameField ? 'visible' : 'hidden'})`, `password field ${data.passwordField ? 'found' : 'missing'} (${data.visiblePasswordField ? 'visible' : 'hidden'})`, ...(data.loginTriggers || []).map((item: any) => `trigger ${item.className || '(no class)'}: ${item.text || '(no text)'} (${item.visible ? 'visible' : 'hidden'})`), ...(data.popupCloseButtons || []).map((item: any) => `popup close ${item.text || '(no text)'} (${item.visible ? 'visible' : 'hidden'})`), ...(data.visibleErrors || [])].filter(Boolean).join(' · ');
        setBrowserStatus(detail); log(detail, true);
      }
      else if (event?.type === 'status') { const text = event.data?.message || 'Phone monitoring is running.'; setBrowserStatus(text); log(text); }
      else if (event?.type === 'error') {
        const message = String(event.data?.message || 'Unknown error'); setBrowserStatus(`Phone trade error: ${message}`); log(message, true, deviceMatch?.match_key);
        webView.current?.injectJavaScript('window.__ctPhoneOrderRunner=false;true;');
        if (deviceMatch) {
          const mk = deviceMatch.match_key;
          setTimeout(() => setStartedDeviceMatches(prev => prev.filter(k => k !== mk)), 3000);
          void fetch(`${API_BASE}/matches/${encodeURIComponent(mk)}/progress`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ event: 'browser_error', details: { message } }) }).catch(() => undefined);
        }
      }
      else if (event?.type === 'entry_taken') { log(`Entry taken successfully at odds ${event.data?.odds}. Monitoring for exit...`, false, deviceMatch?.match_key); setPhoneEntryConfirmed(true); setBrowserStatus(`ENTRY matched on phone · ${event.data?.runner} @ ${event.data?.odds} · stake ${event.data?.stake}`); void refresh(true); }
      else if (event?.type === 'exit_taken') {
        const mk = deviceMatch?.match_key;
        log(`Exit completed (${event.data?.runner} @ ${event.data?.odds}).`, false, mk);
        setBrowserStatus(`EXIT matched on phone · ${event.data?.runner} @ ${event.data?.odds}`);
        if (mk) {
          setCompletedLocalKeys(prev => prev.includes(mk) ? prev : [...prev, mk]);
          setStartedDeviceMatches(previous => previous.filter(key => key !== mk));
          const cur = snapshot.progress?.[mk] || {};
          const newLocalTrade: Trade & { completedAt: number } = {
            id: Date.now(), match_key: mk, teams: deviceMatch?.teams || mk, status: 'COMPLETED',
            entry_team: cur.entry_team || event.data?.runner, entry_odds: cur.entry_odds,
            exit_odds: event.data?.odds, stake: cur.entry_stake ?? event.data?.stake,
            exit_time: new Date().toLocaleTimeString(), completedAt: Date.now(),
          };
          setLocalCompletedTrades(prev => {
            const next = [newLocalTrade, ...prev.filter(t => t.match_key !== mk && Date.now() - t.completedAt < 86400000)];
            void SecureStore.setItemAsync('trades.completed.local', JSON.stringify(next));
            return next;
          });
          setSnapshot(prev => {
            const moving = prev.active.find(t => t.match_key === mk);
            const cur = prev.progress?.[mk] || {};
            const nextCompleted = prev.completed.some(t => t.match_key === mk) ? prev.completed
              : [{ id: moving?.id ?? Date.now(), match_key: mk, teams: moving?.teams || deviceMatch?.teams || mk, status: 'COMPLETED', entry_team: cur.entry_team, entry_odds: cur.entry_odds, exit_odds: event.data?.odds, stake: cur.entry_stake ?? event.data?.stake }, ...prev.completed];
            return { ...prev, active: prev.active.filter(t => t.match_key !== mk), completed: nextCompleted, scheduled: prev.scheduled.filter(m => m.match_key !== mk) };
          });
        }
        setDeviceMatch(null);
        void refresh(true);
      }
      else if (event?.type === 'progress') {
        log(String(event.data?.event || 'Phone trade progress').replaceAll('_', ' '));
        let saved = false;
        try {
          const key = `trade.progress.${event.data.key}`;
          const existing = await SecureStore.getItemAsync(key);
          const local = existing ? JSON.parse(existing) : {};
          const patch = event.data.details || {};
          const next = event.data.event === 'entry_taken' ? { ...local, entry_taken: true, entry_team: patch.entry_team, entry_odds: patch.entry_odds, entry_stake: patch.entry_stake }
            : event.data.event === 'exit_taken' ? { ...local, exit_taken: true, exit_team: patch.exit_team, exit_odds: patch.exit_odds, exit_stake: patch.exit_stake }
            : { ...local, [event.data.event]: true };
          await SecureStore.setItemAsync(key, JSON.stringify(next));
        } catch { setBrowserStatus('Could not persist phone trade progress securely; keep the app open.'); }
        try {
          const response = await fetch(`${API_BASE}/matches/${encodeURIComponent(event.data.key)}/progress`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ event: event.data.event, details: event.data.details }) });
          saved = response.ok;
          if (!saved) setBrowserStatus(`Phone order confirmed but server progress sync failed (${response.status}).`);
        } catch { setBrowserStatus('Phone order confirmed but server progress sync failed; keep the phone connected.'); }
        setSnapshot(prev => {
          const key = event.data.key;
          const cur = prev.progress?.[key] || {};
          const p = event.data.details || {};
          const upd = event.data.event === 'entry_taken' ? { ...cur, entry_taken: 1, entry_team: p.entry_team, entry_odds: p.entry_odds, entry_stake: p.entry_stake, error_message: '' }
            : event.data.event === 'exit_taken' ? { ...cur, exit_taken: 1, exit_team: p.exit_team, exit_odds: p.exit_odds, exit_stake: p.exit_stake, error_message: '' }
            : { ...cur, [event.data.event]: 1 };
          const isExit = event.data.event === 'exit_taken';
          const moving = isExit ? prev.active.find(t => t.match_key === key) : undefined;
          const nextActive = isExit ? prev.active.filter(t => t.match_key !== key) : prev.active;
          const nextCompleted = isExit && !prev.completed.some(t => t.match_key === key)
            ? [{ id: moving?.id ?? Date.now(), match_key: key, teams: moving?.teams || deviceMatch?.teams || key, status: 'COMPLETED', entry_team: cur.entry_team, entry_odds: cur.entry_odds, exit_odds: p.exit_odds, stake: cur.entry_stake ?? p.exit_stake }, ...prev.completed]
            : prev.completed;
          const nextScheduled = isExit ? prev.scheduled.filter(m => m.match_key !== key) : prev.scheduled;
          return { ...prev, active: nextActive, completed: nextCompleted, scheduled: nextScheduled, progress: { ...prev.progress, [key]: upd } };
        });
        webView.current?.injectJavaScript(`window.__ctProgressReply&&window.__ctProgressReply(${JSON.stringify(event.data.id)},${saved});true;`);
      }
      else setBrowserStatus(message);
    } catch { setBrowserStatus(message); }
  };

  const onPhoneBrowserLoad = (url: string) => {
    if (!deviceMatch) return;
    if (phoneAuthenticated.current && /\/sport\/?$/i.test(url)) {
      loadedOrderPage.current = deviceMatch.match_key;
      setBrowserStatus(`Finding ${deviceMatch.teams} on ProTrader…`);
      setTimeout(() => webView.current?.injectJavaScript(buildPhoneOrderScript({ ...deviceMatch, progress: snapshot.progress?.[deviceMatch.match_key] || deviceMatch.progress || {} }, API_BASE)), 800);
      return;
    }
    if (loadedOrderPage.current === deviceMatch.match_key || (!/\/event-detail\//i.test(url) && Boolean(browserScript))) return;
    loadedOrderPage.current = deviceMatch.match_key;
    setBrowserStatus(`Phone order monitor starting for ${deviceMatch.teams}…`);
    setTimeout(() => webView.current?.injectJavaScript(buildPhoneOrderScript({ ...deviceMatch, progress: snapshot.progress?.[deviceMatch.match_key] || deviceMatch.progress || {} }, API_BASE)), 1000);
  };

  const matches = snapshot.matches.filter(m => (m.sport ?? 'cricket') === sport && (m.category ?? '') === feed && hasOdds(m));
  const scheduled = snapshot.scheduled.filter(m => (m.sport ?? 'cricket') === sport);
  const scheduledKeys = new Set(snapshot.scheduled.map(m => m.match_key));
  const completedKeys = new Set(snapshot.completed.map(t => t.match_key));
  const trades = snapshot.active.filter(t => scheduled.some(m => m.match_key === t.match_key));
  const serverCompleted = snapshot.completed.filter(t => scheduled.some(m => m.match_key === t.match_key) || !snapshot.scheduled.some(m => m.match_key === t.match_key));
  const completed = [...serverCompleted, ...localCompletedTrades.filter(lt => !serverCompleted.some(st => st.match_key === lt.match_key))];

  const startEditing = (m: Match) => {
    const teams = splitTeams(m.teams);
    const oldTeam = m.entry_team === 'Team A' ? teams[0] : m.entry_team === 'Team B' ? teams[1] : (m.entry_team || 'Favorites');
    setEditing(m);
    setDraft({
      innings: m.strategy_saved ? (m.innings || defaultDraft.innings) : defaultDraft.innings,
      over_number: String(m.strategy_saved ? (m.over_number ?? defaultDraft.over_number) : defaultDraft.over_number),
      entry_team: m.strategy_saved ? oldTeam : (defaultDraft.entry_team === 'Team A' ? (teams[0] || 'Favorites') : defaultDraft.entry_team === 'Team B' ? (teams[1] || 'Favorites') : defaultDraft.entry_team),
      entry_min_odds: String(m.strategy_saved ? (m.entry_min_odds ?? defaultDraft.entry_min_odds) : defaultDraft.entry_min_odds),
      entry_max_odds: String(m.strategy_saved ? (m.entry_max_odds ?? defaultDraft.entry_max_odds) : defaultDraft.entry_max_odds),
      exit_odds: String(m.strategy_saved ? (m.exit_odds ?? defaultDraft.exit_odds) : defaultDraft.exit_odds),
      stake: String(m.strategy_saved ? (m.stake ?? defaultDraft.stake) : defaultDraft.stake),
      crex_team1: m.crex_team1 || '', crex_team2: m.crex_team2 || '',
    });
  };
  const saveStrategy = async () => {
    if (!editing) return;
    if (sport === 'cricket' && (!draft.crex_team1.trim() || !draft.crex_team2.trim())) {
      Alert.alert('CREX team names required', 'Enter both team names exactly as they appear on the CREX scorecard.'); return;
    }
    if (Number(draft.entry_min_odds) > Number(draft.entry_max_odds)) {
      Alert.alert('Invalid odds range', 'Minimum entry odds cannot exceed maximum entry odds.'); return;
    }
    if (Number(draft.stake) < 50) { Alert.alert('Stake too low', 'The configured stake must be at least ₹50 so the app can place the matching exit order.'); return; }
    const body: Record<string, unknown> = {
      innings: draft.innings, over_number: Number(draft.over_number), entry_team: draft.entry_team,
      entry_min_odds: Number(draft.entry_min_odds), entry_max_odds: Number(draft.entry_max_odds),
      exit_odds: Number(draft.exit_odds), stake: Number(draft.stake), crex_team1: draft.crex_team1.trim(), crex_team2: draft.crex_team2.trim(), enabled: true,
    };
    if (await command(`/matches/${encodeURIComponent(editing.match_key)}`, 'PATCH', body)) setEditing(null);
  };
  const saveDefaults = async () => {
    if (![defaultDraft.entry_min_odds, defaultDraft.entry_max_odds, defaultDraft.exit_odds, defaultDraft.stake].every(v => Number.isFinite(Number(v))) || Number(defaultDraft.entry_min_odds) <= 1 || Number(defaultDraft.entry_max_odds) < Number(defaultDraft.entry_min_odds) || Number(defaultDraft.exit_odds) <= 1 || Number(defaultDraft.stake) < 50) {
      Alert.alert('Invalid defaults', 'Enter valid odds and a stake of at least 50.'); return;
    }
    try { await SecureStore.setItemAsync('strategy.defaults', JSON.stringify(defaultDraft)); Alert.alert('Defaults saved', 'New matches will use these values when you edit their schedule.'); }
    catch { Alert.alert('Could not save defaults', 'Android secure storage is unavailable.'); }
  };

  return <SafeAreaView style={s.safe}><StatusBar style="light"/>
    {page !== 'ProTrader' && <View style={s.header}>
      <View style={s.brand}><View style={s.logo}><Text style={[s.logoText, { fontSize: 14 }]}>CT</Text></View><View><Text style={s.brandText}>Cric<Text style={{ color: C.green }}>Trader</Text></Text><Text style={s.caption}>LIVE MATCH CONTROL</Text></View></View>
      <Pressable style={s.refresh} onPress={() => void refresh()}><Text style={s.refreshText}>↻</Text></Pressable>
    </View>}

    {page !== 'ProTrader' && <View style={s.status}><View style={[s.dot, { backgroundColor: error || snapshot.errors.length ? C.red : API_BASE ? C.green : C.amber }]}/><Text style={s.statusText}>{error || snapshot.errors[0]?.detail || (API_BASE ? `Live · Updated ${updated || 'Ã¢â‚¬â€'}` : 'Set API URL in .env')}</Text>{loading && <ActivityIndicator size="small" color={C.blue}/>}</View>}

    {page === 'Home' && <View style={s.feedTabs}>{([{ key: 'inplay', label: `In-play (${snapshot.matches.filter(m => m.sport === sport && m.category === 'inplay' && hasOdds(m)).length})` }, { key: 'upcoming', label: `Today (${snapshot.matches.filter(m => m.sport === sport && m.category === 'upcoming' && hasOdds(m)).length})` }] as const).map(x => <Pressable key={x.key} onPress={() => { setFeed(x.key); setSelected([]); }} style={[s.feedTab, feed === x.key && s.feedTabOn]}><Text style={[s.feedText, feed === x.key && s.feedTextOn]}>{x.label}</Text></Pressable>)}</View>}

    <View style={page === 'ProTrader' ? { flex: 1 } : s.hiddenBrowser}><View style={{ flex: 9 }}><WebView<any> style={{ flex: 1 }} ref={webView} source={PROTRADER_SOURCE} onLoadEnd={(event: any) => { const url = event.nativeEvent.url; if (loginRouteRetryPending.current && browserScript) { loginRouteRetryPending.current = false; setTimeout(() => webView.current?.injectJavaScript(browserScript), 800); } onPhoneBrowserLoad(url); }} onMessage={(event: any) => void handlePhoneBrowserMessage(event.nativeEvent.data)} onError={(event: any) => { const detail = "Phone browser error: " + event.nativeEvent.description; setBrowserStatus(detail); log(detail, true); }} onHttpError={(event: any) => { const detail = "ProTrader HTTP " + event.nativeEvent.statusCode + " · " + event.nativeEvent.description; setBrowserStatus(detail); log(detail, true); }} javaScriptEnabled domStorageEnabled sharedCookiesEnabled thirdPartyCookiesEnabled setSupportMultipleWindows={false} originWhitelist={['https://*']} onShouldStartLoadWithRequest={(request: any) => { const host = request.url.match(/^https:\/\/([^/]+)/i)?.[1]?.toLowerCase(); return Boolean(host && (host === 'protrader247.com' || host.endsWith('.protrader247.com'))); }}/></View>{page === 'ProTrader' && <View style={[s.status, { flex: 1, height: undefined, marginVertical: 4 }]}><Text style={s.statusText} numberOfLines={2}>{browserStatus}</Text><Pressable onPress={() => setPage('Settings')}><Text style={s.stop}>SETTINGS</Text></Pressable></View>}</View>

    {page === 'ProTrader' && deviceMatch && !phoneEntryConfirmed && !snapshot.progress?.[deviceMatch.match_key]?.entry_taken && <View style={{ paddingHorizontal: 18, paddingVertical: 6, alignItems: 'center' }}><Pressable onPress={() => Alert.alert('Stop before entry?', `Cancel phone entry monitoring for ${deviceMatch.teams}?`, [{ text: 'Keep monitoring', style: 'cancel' }, { text: 'Stop entry', style: 'destructive', onPress: () => void command(`/matches/${encodeURIComponent(deviceMatch.match_key)}`, 'PATCH', { enabled: false }) }])}><Text style={s.stop}>STOP ENTRY MONITORING</Text></Pressable></View>}
    {page !== 'ProTrader' && <ScrollView style={s.body} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void refresh()} tintColor={C.green}/> }>
      {page === 'Home' && <>
        <View style={s.headingRow}><View><Text style={s.title}>{feed === 'inplay' ? 'In-play matches' : "Today's matches"}</Text><Text style={s.subtitle}>Only matches with available odds · {matches.length} matches</Text></View>{selected.length > 0 && <Pressable disabled={busy} style={s.primary} onPress={async () => { if (await command('/matches/scheduled', 'POST', { match_keys: selected })) { setSelected([]); setPage('Scheduled'); } }}><Text style={s.primaryText}>Schedule ({selected.length})</Text></Pressable>}</View>
        {matches.map(m => { const isCompleted = completedKeys.has(m.match_key) || completedLocalKeys.includes(m.match_key); const locked = isCompleted || scheduledKeys.has(m.match_key); return <MatchCard key={m.match_key} match={m} locked={locked} completedBadge={isCompleted} selected={selected.includes(m.match_key)} onPress={() => { if (!locked) setSelected(v => v.includes(m.match_key) ? v.filter(k => k !== m.match_key) : [...v, m.match_key]); }}/>; })}
        {!loading && matches.length === 0 && <Empty title={snapshot.errors.length ? 'Match feed unavailable' : API_BASE ? 'No matches with odds right now' : 'Connect the Flask API'} detail={error || snapshot.errors[0]?.detail || 'Matches appear here when ProTrader has odds available.'}/>}
      </>}

      {page === 'Scheduled' && <>
        <View style={s.headingRow}><View><Text style={s.title}>Scheduled Matches</Text><Text style={s.subtitle}>{scheduled.length} matches · strategy settings</Text></View><Pressable onPress={() => Alert.alert('Stop all monitoring?', 'This pauses all scheduled strategies.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Stop all', style: 'destructive', onPress: () => void command('/monitoring/stop-all', 'POST') }])}><Text style={s.stop}>STOP ALL</Text></Pressable></View>
        {editing && <StrategyForm match={editing} sport={sport} draft={draft} setDraft={setDraft} busy={busy} onCancel={() => setEditing(null)} onSave={() => void saveStrategy()}/>}
        {scheduled.map(m => <MatchCard key={m.match_key} match={m} scheduled progress={snapshot.progress[m.match_key]} monitorInfo={snapshot.monitoring[m.match_key]} expanded={Boolean(expandedCards[m.match_key])} onToggleExpand={() => setExpandedCards(prev => ({ ...prev, [m.match_key]: !prev[m.match_key] }))} onEdit={() => startEditing(m)} onDelete={() => Alert.alert('Remove scheduled match?', m.teams, [{ text: 'Cancel', style: 'cancel' }, { text: 'Remove', style: 'destructive', onPress: () => void command(`/matches/${encodeURIComponent(m.match_key)}`, 'DELETE') }])}/>)}
        {!loading && scheduled.length === 0 && <Empty title="No scheduled matches" detail="Choose odds-enabled matches from Home and tap Schedule."/>}
      </>}

      {page === 'Trades' && <>
        <View style={s.headingRow}><View><Text style={s.title}>Trades</Text><Text style={s.subtitle}>{trades.length} active · {completed.length} completed</Text></View></View>
        <View style={[s.feedTabs, { marginHorizontal: 0, marginTop: 0, marginBottom: 12 }]}>
          <Pressable onPress={() => setTradeTab('active')} style={[s.feedTab, tradeTab === 'active' && s.feedTabOn]}><Text style={[s.feedText, tradeTab === 'active' && s.feedTextOn]}>Active ({trades.length})</Text></Pressable>
          <Pressable onPress={() => setTradeTab('completed')} style={[s.feedTab, tradeTab === 'completed' && s.feedTabOn]}><Text style={[s.feedText, tradeTab === 'completed' && s.feedTextOn]}>Completed ({completed.length})</Text></Pressable>
        </View>
        {tradeTab === 'active' ? (trades.length ? <TradeSection title="ACTIVE TRADES" items={trades}/> : <Empty title="No active trades" detail="Active entries will appear here."/>)
          : (completed.length ? <TradeSection title="COMPLETED TRADES" items={completed} onDelete={trade => Alert.alert('Delete completed trade?', trade.teams, [{ text: 'Cancel', style: 'cancel' }, { text: 'Delete', style: 'destructive', onPress: () => { setCompletedLocalKeys(prev => prev.filter(k => k !== trade.match_key)); setLocalCompletedTrades(prev => { const next = prev.filter(t => t.match_key !== trade.match_key); void SecureStore.setItemAsync('trades.completed.local', JSON.stringify(next)); return next; }); void SecureStore.deleteItemAsync(`trade.progress.${trade.match_key}`); if (snapshot.completed.some(st => st.id === trade.id)) void command(`/trades/${trade.id}`, 'DELETE'); } }])}/> : <Empty title="No completed trades" detail="Completed exits will appear here."/>)}
      </>}

      {page === 'Errors' && <><View style={s.headingRow}><View><Text style={s.title}>Errors</Text><Text style={s.subtitle}>{snapshot.errors.length} current issues</Text></View></View>{snapshot.errors.map((e, i) => <View key={i} style={s.errorCard}><Text style={s.errorTitle}>âš   {e.title}</Text><Text style={s.cardMeta}>{e.detail}</Text><Text style={s.cardMeta}>{e.time || ''}</Text></View>)}<Text style={s.section}>RECENT DEVICE LOGS</Text>{activityLogs.slice(0,8).map((item,i)=><Text key={`errlog-${i}`} style={[s.cardMeta,{marginBottom:7,color:item.error?C.red:C.muted}]}>{item.time} | {item.text}</Text>)}{!snapshot.errors.length && <Empty title="No current errors" detail="Monitoring and browser issues will appear here."/>}</>}
      {page === 'Logs' && <>
        <View style={s.headingRow}><View><Text style={s.title}>Logs</Text><Text style={s.subtitle}>{snapshot.scheduled.length} matches · tap a match to expand</Text></View><Pressable onPress={() => setActivityLogs([])}><Text style={s.stop}>CLEAR ALL DEVICE</Text></Pressable></View>
        {Array.from(new Map([...snapshot.scheduled, ...snapshot.completed, ...localCompletedTrades].map(m => [m.match_key, { match_key: m.match_key, teams: m.teams }])).values()).filter(m => !hiddenLogKeys.includes(m.match_key)).map(m => {
          const isOpen = Boolean(expandedLogs[m.match_key]);
          const monLogs = snapshot.monitor_logs_by_key?.[m.match_key] ?? [];
          const devLogs = activityLogs.filter(x => !x.matchKey || x.matchKey === m.match_key).slice(0, 12);
          return <View key={`log-${m.match_key}`} style={s.card}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
              <Pressable onPress={() => setExpandedLogs(p => ({ ...p, [m.match_key]: !p[m.match_key] }))} style={{ flex: 1 }}>
                <Text style={s.teams}>{m.teams}</Text><Text style={s.cardMeta}>{monLogs.length} monitor · {devLogs.length} device</Text>
              </Pressable>
              <Pressable onPress={() => { setHiddenLogKeys(p => [...p, m.match_key]); setActivityLogs(rows => { const next = rows.filter(r => r.matchKey !== m.match_key); void SecureStore.setItemAsync('logs.device.local', JSON.stringify(next)); return next; }); void command(`/matches/${encodeURIComponent(m.match_key)}/logs/clear`, 'POST'); }} style={{ paddingHorizontal: 8 }}><Text style={[s.cardMeta, { color: C.red, fontWeight: '700' }]}>Delete</Text></Pressable>
              <Pressable onPress={() => setExpandedLogs(p => ({ ...p, [m.match_key]: !p[m.match_key] }))}><Text style={[s.cardMeta, { color: C.blue, fontWeight: '700' }]}>{isOpen ? '▲ Hide' : '▼ Expand'}</Text></Pressable>
            </View>
            {isOpen && <View style={{ marginTop: 10, borderTopWidth: 1, borderTopColor: C.line, paddingTop: 8 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                <Text style={[s.section, { marginTop: 0, marginBottom: 0 }]}>MONITORING LOGS (LATEST 2)</Text>
                <Pressable onPress={() => void command(`/matches/${encodeURIComponent(m.match_key)}/logs/clear`, 'POST')}><Text style={[s.cardMeta, { color: C.red }]}>Clear Monitor</Text></Pressable>
              </View>
              {monLogs.length ? monLogs.map((line, i) => <View key={`ml-${i}`} style={{ backgroundColor: C.bg, borderColor: C.line, borderWidth: 1, borderRadius: 8, padding: 8, marginBottom: 6 }}><Text style={s.cardMeta}>{line}</Text></View>) : <Text style={s.cardMeta}>No monitoring logs yet.</Text>}
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: 8, marginBottom: 6 }}>
                <Text style={[s.section, { marginTop: 0, marginBottom: 0 }]}>DEVICE LOGS</Text>
                <Pressable onPress={() => setActivityLogs(rows => rows.filter(r => r.matchKey && r.matchKey !== m.match_key))}><Text style={[s.cardMeta, { color: C.red }]}>Clear Device</Text></Pressable>
              </View>
              {devLogs.length ? devLogs.slice(0, 6).map((item, i) => <View key={`dl-${i}`} style={{ backgroundColor: item.error ? '#2b1d28' : C.bg, borderColor: item.error ? '#633742' : C.line, borderWidth: 1, borderRadius: 8, padding: 8, marginBottom: 6 }}><Text style={[s.cardMeta, { color: item.error ? C.red : C.text }]}>{item.time} | {item.text}</Text></View>) : <Text style={s.cardMeta}>No device logs yet.</Text>}
            </View>}
          </View>;
        })}
        {!snapshot.scheduled.length && !activityLogs.length && <Empty title="No logs yet" detail="Schedule a match to view its monitoring and device logs."/>}
      </>}
      {page === 'Settings' && <>
        <View style={s.headingRow}><View><Text style={s.title}>Settings</Text><Text style={s.subtitle}>This device's ProTrader connection</Text></View></View>
        <DefaultStrategySettings draft={defaultDraft} setDraft={setDefaultDraft} editing={editingDefaults} onEdit={() => setEditingDefaults(true)} onCancel={() => setEditingDefaults(false)} onSave={() => { void saveDefaults(); setEditingDefaults(false); }}/>
        <View style={s.card}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <View style={{ flex: 1 }}><Text style={s.formTitle}>ProTrader credentials</Text><Text style={s.cardMeta}>{credentialsSaved ? 'Saved encrypted on this phone.' : 'Not saved yet.'}</Text></View>
            {!editingCredentials && <Pressable style={s.primary} onPress={() => setEditingCredentials(true)}><Text style={s.primaryText}>Edit</Text></Pressable>}
          </View>
          {editingCredentials && <View style={{ marginTop: 12 }}>
            <View style={s.formField}><Text style={s.formLabel}>Username</Text><TextInput autoCapitalize="none" autoCorrect={false} value={proTraderUsername} onChangeText={setProTraderUsername} style={s.formInput}/></View>
            <View style={s.formField}><Text style={s.formLabel}>Password</Text><TextInput secureTextEntry value={proTraderPassword} onChangeText={setProTraderPassword} style={s.formInput}/></View>
            <View style={s.formActions}><Pressable onPress={() => setEditingCredentials(false)}><Text style={s.cardMeta}>Cancel</Text></Pressable><Pressable onPress={() => void clearCredentials()}><Text style={[s.cardMeta, { color: C.red }]}>Clear</Text></Pressable><Pressable style={s.primary} onPress={() => void saveCredentials()}><Text style={s.primaryText}>Save changes</Text></Pressable></View>
          </View>}
        </View>
        <View style={s.card}>
          <Text style={s.formTitle}>Runtime status</Text>
          <Text style={s.cardMeta}>{browserStatus}</Text>
          <View style={[s.formActions, { marginTop: 12 }]}>
            <Pressable onPress={() => { phoneAuthenticated.current = false; setStartedDeviceMatches([]); webView.current?.injectJavaScript('window.__ctProTraderAuthenticated=false;true;'); setBrowserStatus('Session reset. Ready to retry.'); }}><Text style={[s.cardMeta, { color: C.red }]}>Reset</Text></Pressable>
            <Pressable style={[s.primary, { backgroundColor: C.blue }]} onPress={() => { phoneAuthenticated.current = false; webView.current?.injectJavaScript('window.__ctProTraderAuthenticated=false;true;'); void openProTrader(); }}><Text style={s.primaryText}>Login Test</Text></Pressable>
            <Pressable style={s.primary} onPress={() => setPage('ProTrader')}><Text style={s.primaryText}>Live</Text></Pressable>
          </View>
          <Text style={s.hint}>Tap Show ProTrader to view the live ProTrader screen on this phone.</Text>
        </View>
      </>}
      <Text style={s.footer}>CricTrader Mobile · {sport}</Text>
    </ScrollView>}

    <View style={s.nav}>{([['Home', 'H'], ['Scheduled', 'S'], ['Trades', 'T'], ['Errors', '!'], ['Logs', 'L'], ['Settings', '⚙'], ['ProTrader', '⇄']] as [Page, string][]).map(([name, icon]) => <Pressable key={name} style={s.navItem} onPress={() => setPage(name)}><Text style={[s.navIcon, page === name && s.navActive]}>{icon}</Text><Text style={[s.navLabel, page === name && s.navActive]}>{name === 'ProTrader' ? 'Live' : name}</Text></Pressable>)}</View>
  </SafeAreaView>;
}

function Empty({ title, detail }: { title: string; detail: string }) { return <View style={s.empty}><Text style={s.emptyTitle}>{title}</Text><Text style={s.emptyText}>{detail}</Text></View>; }
function StrategyForm({ match, sport, draft, setDraft, busy, onCancel, onSave }: { match: Match; sport: Sport; draft: Draft; setDraft: React.Dispatch<React.SetStateAction<Draft>>; busy: boolean; onCancel: () => void; onSave: () => void }) {
  const names = splitTeams(match.teams);
  const choose = (key: 'innings' | 'entry_team', value: string) => setDraft(d => ({ ...d, [key]: value }));
  const field = (key: keyof Draft, label: string, keyboardType: 'default' | 'decimal-pad' = 'decimal-pad', upper = false) => <View style={s.formField} key={key}><Text style={s.formLabel}>{label}</Text><TextInput keyboardType={keyboardType} autoCapitalize={upper ? 'characters' : 'words'} value={draft[key]} onChangeText={v => setDraft(d => ({ ...d, [key]: upper ? v.toUpperCase() : v }))} style={s.formInput}/></View>;
  return <View style={s.card}>
    <Text style={s.formTitle}>Strategy · {match.teams}</Text>
    {sport === 'cricket' && <><Text style={s.formLabel}>Monitor from innings</Text><View style={s.choiceRow}>{['First Innings', 'Second Innings'].map(v => <Choice key={v} text={v} active={draft.innings === v} onPress={() => choose('innings', v)}/>)}</View>{field('over_number', 'Target over') }</>}
    <Text style={s.formLabel}>Entry team</Text><View style={s.choiceRow}>{['Favorites', ...names].map(v => <Choice key={v} text={v} active={draft.entry_team === v} onPress={() => choose('entry_team', v)}/>)}</View>
    <View style={s.formGrid}>{field('entry_min_odds', 'Minimum entry odds')}{field('entry_max_odds', 'Maximum entry odds')}{field('exit_odds', 'Exit odds')}{field('stake', 'Stake ₹')}</View>
    {sport === 'cricket' && <><Text style={s.formLabel}>CREX team names (exactly as shown on CREX)</Text><View style={s.formGrid}>{field('crex_team1', 'CREX Team 1', 'default', true)}{field('crex_team2', 'CREX Team 2', 'default', true)}</View></>}
    <Text style={s.hint}>The server checks the selected innings and target over. When its trigger is ready, this phone opens ProTrader and handles entry and exit here.</Text>
    <View style={s.formActions}><Pressable onPress={onCancel}><Text style={s.cardMeta}>Cancel</Text></Pressable><Pressable disabled={busy} style={s.primary} onPress={onSave}><Text style={s.primaryText}>{busy ? 'Saving…' : 'Save & start monitoring'}</Text></Pressable></View>
  </View>;
}
function DefaultStrategySettings({ draft, setDraft, editing, onEdit, onCancel, onSave }: { draft: Draft; setDraft: React.Dispatch<React.SetStateAction<Draft>>; editing: boolean; onEdit: () => void; onCancel: () => void; onSave: () => void }) {
  const field = (key: keyof Draft, label: string) => <View style={s.formField} key={key}><Text style={s.formLabel}>{label}</Text><TextInput keyboardType="decimal-pad" value={draft[key]} onChangeText={v => setDraft(d => ({ ...d, [key]: v }))} style={s.formInput}/></View>;
  return <View style={s.card}>
    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
      <View style={{ flex: 1, paddingRight: 8 }}>
        <Text style={s.formTitle}>Default schedule values</Text>
        <Text style={s.cardMeta}>{draft.innings} · Over {draft.over_number} · {draft.entry_team} · Entry {draft.entry_min_odds}-{draft.entry_max_odds} · Exit 1.01-{draft.exit_odds} · ₹{draft.stake}</Text>
      </View>
      {!editing && <Pressable style={s.primary} onPress={onEdit}><Text style={s.primaryText}>Edit</Text></Pressable>}
    </View>
    {editing && <View style={{ marginTop: 12 }}>
      <View style={s.choiceRow}>{['First Innings', 'Second Innings'].map(v => <Choice key={v} text={v} active={draft.innings === v} onPress={() => setDraft(d => ({ ...d, innings: v }))}/>)}</View>
      <View style={s.formGrid}>{field('over_number', 'Target over')}{field('entry_min_odds', 'Minimum entry odds')}{field('entry_max_odds', 'Maximum entry odds')}{field('exit_odds', 'Exit odds')}{field('stake', 'Stake')}</View>
      <Text style={s.formLabel}>Default entry side</Text><View style={s.choiceRow}>{['Favorites', 'Team A', 'Team B'].map(v => <Choice key={v} text={v} active={draft.entry_team === v} onPress={() => setDraft(d => ({ ...d, entry_team: v }))}/>)}</View>
      <View style={s.formActions}><Pressable onPress={onCancel}><Text style={s.cardMeta}>Cancel</Text></Pressable><Pressable style={s.primary} onPress={onSave}><Text style={s.primaryText}>Save changes</Text></Pressable></View>
    </View>}
  </View>;
}
function Choice({ text, active, onPress }: { text: string; active: boolean; onPress: () => void }) { return <Pressable onPress={onPress} style={[s.choice, active && s.choiceOn]}><Text style={[s.choiceText, active && s.choiceTextOn]}>{text}</Text></Pressable>; }
function TradeSection({ title, items, onDelete }: { title: string; items: Trade[]; onDelete?: (trade: Trade) => void }) {
  return <><Text style={s.section}>{title} · {items.length}</Text>{items.map(t => <View key={t.id} style={s.card}>
    <View style={s.cardTop}><View style={[s.liveDot, { backgroundColor: t.status === 'ACTIVE' ? C.green : C.blue }]}/><Text style={s.cardMeta}>{t.status}</Text><View style={{ flex: 1 }}/>{onDelete && <Pressable onPress={() => onDelete(t)}><Text style={[s.iconText, { color: C.red }]}>Delete</Text></Pressable>}</View>
    <Text style={s.teams}>{t.teams}</Text><Text style={s.cardMeta}>Entry {t.entry_odds ?? '-'} · Exit {t.exit_odds ?? '-'} · Stake {t.stake ?? '-'}</Text><Text style={[s.tradePnl, { color: (t.profit_loss ?? 0) >= 0 ? C.green : C.red }]}>P/L {t.profit_loss ?? '-'}</Text>{t.entry_time && <Text style={s.cardMeta}>Entry time · {t.entry_time}</Text>}{t.exit_time && <Text style={s.cardMeta}>Exit time · {t.exit_time}</Text>}{t.notes && <Text style={s.cardMeta}>{t.notes}</Text>}
  </View>)}</>;
}

function MatchCard({ match, selected, scheduled, locked, completedBadge, progress, monitorInfo, expanded, onToggleExpand, onPress, onEdit, onDelete }: { match: Match; selected?: boolean; scheduled?: boolean; locked?: boolean; completedBadge?: boolean; progress?: Record<string, any>; monitorInfo?: { launch_ready?: boolean; status?: string; message?: string; diagnostic?: string; current_innings?: number | null; current_over?: number | null }; expanded?: boolean; onToggleExpand?: () => void; onPress?: () => void; onEdit?: () => void; onDelete?: () => void }) {
  const monitorMessage = monitorInfo?.message;
  const status = progress?.exit_taken ? 'EXIT TAKEN' : progress?.exit_monitoring_started ? 'EXIT MONITORING' : progress?.entry_taken ? 'ENTRY TAKEN' : progress?.entry_monitoring_started ? 'ENTRY MONITORING' : monitorMessage || (scheduled ? (match.enabled ? 'Monitoring enabled' : 'Monitoring paused') : locked ? 'SCHEDULED' : 'Available on ProTrader');
  const hasError = Boolean(progress?.error_message);
  const emDone = Boolean(progress?.entry_taken || monitorInfo?.launch_ready);
  const emState = emDone ? 'done' : hasError ? 'error' : (progress?.entry_monitoring_started || match.enabled) ? 'running' : 'pending';
  const etState = progress?.entry_taken ? 'done' : (hasError && emDone && !progress?.entry_taken) ? 'error' : (emDone && !progress?.entry_taken) ? 'running' : 'pending';
  const xmState = progress?.exit_taken ? 'done' : (hasError && progress?.entry_taken) ? 'error' : (progress?.entry_taken || progress?.exit_monitoring_started) ? 'running' : 'pending';
  const xtState = progress?.exit_taken ? 'done' : (hasError && progress?.exit_monitoring_started && !progress?.exit_taken) ? 'error' : 'pending';
  const stages = [
    { code: 'EM', label: 'Entry Mon', state: emState },
    { code: 'ET', label: 'Entry Taken', state: etState },
    { code: 'XM', label: 'Exit Mon', state: xmState },
    { code: 'XT', label: 'Exit Taken', state: xtState },
  ] as const;
  const stageColors = {
    done: { bg: '#153c34', border: C.green, text: C.green },
    running: { bg: '#332914', border: C.amber, text: C.amber },
    error: { bg: '#3a1a22', border: C.red, text: C.red },
    pending: { bg: C.bg, border: C.line, text: C.muted },
  };
  return <Pressable disabled={locked} onPress={onPress} style={[s.card, selected && s.cardSelected, locked && s.lockedCard]}>
    <View style={s.cardTop}><View style={[s.liveDot, { backgroundColor: match.category === 'inplay' ? C.green : C.blue }]}/><Text style={s.cardMeta}>{match.category === 'inplay' ? 'IN-PLAY' : 'TODAY'} | {match.match_start || 'TIME TBD'}</Text><View style={{ flex: 1 }}/>{scheduled ? <><Pressable onPress={onEdit} style={s.iconBtn}><Text style={s.iconText}>Edit</Text></Pressable><Pressable onPress={onDelete} style={s.iconBtn}><Text style={[s.iconText, { color: C.red }]}>Delete</Text></Pressable></> : locked ? <Text style={[s.scheduledBadge, completedBadge && { color: C.green, borderColor: C.green }]}>{completedBadge ? 'COMPLETED' : 'SCHEDULED'}</Text> : <Text style={[s.check, selected && s.checked]}>{selected ? 'Selected' : 'Select'}</Text>}</View>
    <Text style={s.teams}>{match.teams}</Text><View style={s.cardFoot}><Text style={s.cardMeta}>{status}</Text><Text style={s.odds}>BACK {match.odds?.join(' | ') || '-'}</Text></View>
    {scheduled && <View style={{ marginTop: 10, borderTopWidth: 1, borderTopColor: C.line, paddingTop: 9, gap: 4 }}>
      <Text style={{ color: C.text, fontSize: 11, fontWeight: '700' }}>
        {(match.sport ?? 'cricket') === 'cricket' ? `${match.innings || 'Second Innings'} · Over ${match.over_number ?? '-'}  |  ` : ''}
        Team: {match.entry_team || 'Favorites'}  |  Entry {match.entry_min_odds ?? '-'}-{match.entry_max_odds ?? '-'}  |  Exit 1.01-{match.exit_odds ?? '-'}  |  Stake ₹{match.stake ?? '-'}
      </Text>
      {(match.sport ?? 'cricket') === 'cricket' && <Text style={s.cardMeta}>CREX: {match.crex_team1 || '-'} vs {match.crex_team2 || '-'}</Text>}
    </View>}
    {scheduled && onToggleExpand && <Pressable onPress={onToggleExpand} style={{ marginTop: 8, paddingTop: 6, borderTopWidth: 1, borderTopColor: C.line, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}><Text style={[s.cardMeta, { color: C.blue, fontWeight: '700' }]}>{expanded ? '▲ Hide status' : '▼ Show status (EM · ET · XM · XT)'}</Text><Text style={s.cardMeta}>{monitorInfo?.status || ''}</Text></Pressable>}
    {scheduled && expanded && <View style={{ marginTop: 8 }}>
      <View style={{ flexDirection: 'row', gap: 6 }}>
        {stages.map(st => {
          const c = stageColors[st.state];
          return <View key={st.code} style={{ flex: 1, backgroundColor: c.bg, borderColor: c.border, borderWidth: 1, borderRadius: 8, paddingVertical: 6, alignItems: 'center' }}>
            <Text style={{ color: c.text, fontSize: 11, fontWeight: '800' }}>{st.code}</Text>
            <Text style={{ color: c.text, fontSize: 8 }}>{st.label}</Text>
          </View>;
        })}
      </View>
      {(monitorInfo?.diagnostic || progress?.error_message) && <Text style={[s.cardMeta, { marginTop: 6, color: progress?.error_message ? C.red : C.muted }]}>{progress?.error_message || monitorInfo?.diagnostic}</Text>}
    </View>}
  </Pressable>;
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg, paddingTop: 34 }, hiddenBrowser: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, opacity: 0.01, zIndex: -1 }, lockedCard: { opacity: 0.62 }, scheduledBadge: { color: C.amber, borderColor: C.amber, borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 3, fontSize: 8, fontWeight: '800' }, header: { height: 62, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }, brand: { flexDirection: 'row', alignItems: 'center', gap: 11 }, logo: { width: 36, height: 36, borderRadius: 12, backgroundColor: '#153c3a', alignItems: 'center', justifyContent: 'center' }, logoText: { fontSize: 25, color: C.green, fontWeight: '800' }, brandText: { fontSize: 21, fontWeight: '800', color: C.text }, caption: { color: C.muted, fontSize: 9, letterSpacing: 1.5, marginTop: 2 }, refresh: { width: 40, height: 40, borderRadius: 13, backgroundColor: C.panel, alignItems: 'center', justifyContent: 'center' }, refreshText: { fontSize: 25, color: C.blue }, sportRow: { flexDirection: 'row', paddingHorizontal: 18, paddingVertical: 10, gap: 8 }, sport: { flex: 1, alignItems: 'center', paddingVertical: 11, borderRadius: 12, borderWidth: 1, borderColor: C.line }, sportOn: { backgroundColor: '#183330', borderColor: '#235d4d' }, sportText: { fontSize: 12, color: C.muted, fontWeight: '700' }, sportTextOn: { color: C.green }, status: { height: 34, marginHorizontal: 18, backgroundColor: C.panel, borderRadius: 10, paddingHorizontal: 11, flexDirection: 'row', alignItems: 'center', gap: 8 }, dot: { width: 7, height: 7, borderRadius: 4 }, statusText: { color: C.muted, fontSize: 11, flex: 1 }, feedTabs: { flexDirection: 'row', marginHorizontal: 18, marginTop: 13, backgroundColor: C.panel, borderRadius: 12, padding: 4 }, feedTab: { flex: 1, paddingVertical: 10, alignItems: 'center', borderRadius: 9 }, feedTabOn: { backgroundColor: C.panel2 }, feedText: { color: C.muted, fontSize: 12, fontWeight: '700' }, feedTextOn: { color: C.green }, body: { flex: 1, paddingHorizontal: 18 }, headingRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingTop: 17, paddingBottom: 12 }, title: { color: C.text, fontSize: 22, fontWeight: '800' }, subtitle: { color: C.muted, fontSize: 11, marginTop: 3 }, primary: { backgroundColor: C.green, paddingVertical: 11, paddingHorizontal: 13, borderRadius: 10 }, primaryText: { fontSize: 11, fontWeight: '800', color: '#062017' }, stop: { color: C.red, borderWidth: 1, borderColor: '#6a3740', paddingHorizontal: 10, paddingVertical: 8, borderRadius: 9, fontSize: 9, fontWeight: '800' }, card: { backgroundColor: C.panel, borderRadius: 15, borderWidth: 1, borderColor: C.line, padding: 14, marginBottom: 10 }, cardSelected: { borderColor: C.green, backgroundColor: '#102721' }, cardTop: { flexDirection: 'row', alignItems: 'center', gap: 7, marginBottom: 8 }, liveDot: { width: 7, height: 7, borderRadius: 4 }, cardMeta: { color: C.muted, fontSize: 10 }, teams: { color: C.text, fontWeight: '700', fontSize: 16, marginBottom: 10 }, cardFoot: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 }, odds: { color: C.green, fontWeight: '700', fontSize: 11 }, check: { color: C.blue, fontSize: 19, fontWeight: '700' }, checked: { color: C.green }, iconBtn: { paddingHorizontal: 6 }, iconText: { color: C.blue, fontSize: 19 }, strategy: { color: C.muted, fontSize: 10, marginTop: 10, borderTopWidth: 1, borderTopColor: C.line, paddingTop: 9 }, section: { color: C.blue, fontSize: 10, fontWeight: '800', letterSpacing: 1.1, marginTop: 12, marginBottom: 9 }, formTitle: { color: C.text, fontSize: 14, fontWeight: '800', marginBottom: 12 }, formGrid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 9, marginVertical: 8 }, formField: { width: '48%', marginBottom: 6 }, formLabel: { color: C.muted, fontSize: 10, marginTop: 6, marginBottom: 5 }, formInput: { backgroundColor: C.bg, borderWidth: 1, borderColor: C.line, borderRadius: 9, color: C.text, paddingHorizontal: 10, paddingVertical: 10, fontSize: 13 }, choiceRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 7, marginTop: 7, marginBottom: 10 }, choice: { borderColor: C.line, borderWidth: 1, borderRadius: 9, paddingVertical: 8, paddingHorizontal: 10 }, choiceOn: { borderColor: C.green, backgroundColor: '#153c34' }, choiceText: { color: C.muted, fontSize: 10, fontWeight: '700' }, choiceTextOn: { color: C.green }, hint: { color: C.muted, fontSize: 10, lineHeight: 15, marginTop: 8 }, formActions: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: 14 }, tradePnl: { fontSize: 12, fontWeight: '800', marginTop: 8 }, errorCard: { backgroundColor: '#2b1d28', borderColor: '#633742', borderWidth: 1, borderRadius: 13, padding: 14, marginBottom: 10 }, errorTitle: { color: C.red, fontSize: 13, fontWeight: '800', marginBottom: 8 }, empty: { alignItems: 'center', paddingVertical: 50, paddingHorizontal: 24 }, emptyIcon: { fontSize: 28, marginBottom: 10 }, emptyTitle: { color: C.text, fontSize: 16, fontWeight: '700' }, emptyText: { color: C.muted, fontSize: 12, textAlign: 'center', lineHeight: 19, marginTop: 7 }, footer: { textAlign: 'center', color: '#506078', fontSize: 10, paddingVertical: 15 }, nav: { height: 64, borderTopWidth: 1, borderTopColor: C.line, backgroundColor: '#0a1523', flexDirection: 'row', justifyContent: 'space-around', alignItems: 'center' }, navItem: { flex: 1, alignItems: 'center', gap: 2 }, navIcon: { color: C.muted, fontSize: 19 }, navLabel: { color: C.muted, fontSize: 9 }, navActive: { color: C.green },
});
