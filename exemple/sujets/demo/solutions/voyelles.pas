program voyelles;

{ Vrai si c est une voyelle (a, e, i, o, u, y), majuscule ou minuscule. }
function estVoyelle(c : char) : boolean;
begin
  estVoyelle := upcase(c) in ['A', 'E', 'I', 'O', 'U', 'Y'];
end;

{ Nombre de voyelles de s. }
function nbVoyelles(s : string) : integer;
var
  i, nb : integer;
begin
  nb := 0;
  for i := 1 to length(s) do
    if estVoyelle(s[i]) then
      nb := nb + 1;
  nbVoyelles := nb;
end;

var
  phrase : string;
begin
  write('Phrase : ');
  readln(phrase);
  writeln('Nombre de voyelles : ', nbVoyelles(phrase));
end.
