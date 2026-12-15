// Direct drafts use a colleague ID, so the key survives creation of the real room.
export function roomDraftId(room, userId) {
  if (!room || room.is_group) return room?.id;
  const peerId = room.peer_id || room.participants?.find(person => person.id !== userId)?.id;
  return peerId ? -Number(peerId) : room.id;
}

export function contactRoom(person, userId) {
  return {id:-Number(person.id),peer_id:Number(person.id),is_contact:true,is_group:false,title:person.name,
    contact:person,participants:[{id:userId},person],revision:0,history_after_id:0,last_read_id:0,unread_count:0,
    last_text:'',last_time:null,unavailable:person.on_leave ? person : null};
}
