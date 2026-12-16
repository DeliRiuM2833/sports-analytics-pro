import {el,loadData,gameHeader,when,saveButton,following} from "./shared.js?v=8cd0bdfadb40";
const root=document.getElementById("nba-games");
try {
  const data=await loadData();root.replaceChildren();
  document.getElementById("nba-date").textContent=when(`${data.date}T12:00:00-04:00`,{dateStyle:"full"})+" · Caracas";
  for (const game of data.games) {
    const card=gameHeader(game);card.dataset.gameId=game.id;
    const link=el("a","primary","Ver partido");link.href=`nba-partido.html?id=${encodeURIComponent(game.id)}`;link.style.marginTop="16px";
    card.append(link,saveButton(game,()=>following(data)));root.append(card);
  }
  if (!data.games.length) root.append(el("article","game","Sin partidos NBA programados para la fecha guardada."));
  following(data);
} catch(error) {root.replaceChildren(el("article","game",error.message));}
