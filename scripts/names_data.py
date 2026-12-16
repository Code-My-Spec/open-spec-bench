"""Word lists for the name layer of scripts/redact.py and scripts/publish_scan.py. Standard library only, written by
hand (no download). GIVEN_NAMES: common given names, lowercase. STOPWORDS: common English words, including the ones
that are also given names (will, mark, grace...), so neither a known name's part nor a heuristic hit is ever one of
them. HONORIFICS and GREETINGS: the words a name follows. NOT_SURNAME: capitalised words that follow a given name
in this corpus's prose without making it a person (Phoenix LiveView, Jason Encoder).
"""

_GIVEN = """
aaliyah aaron abbie abby abdul abdullah abel abigail abraham abram ada adam adan addison adela adelaide adele adeline
adil aditi aditya adrian adriana adrienne agatha agnes ahmad ahmed aidan aiden aileen aimee ainsley aisha aiyana
akira akash alain alan alana alanna albert alberta alberto alec alejandra alejandro alessandra alessandro alex alexa
alexander alexandra alexandre alexandria alexei alexis alfie alfonso alfred alfredo ali alice alicia alina alisha
alison alissa alistair alla allan allen allie allison alma alonso alonzo alvaro alvin alyssa amanda amara amari amber
ambrose amelia amelie amina amir amira amit amos amy ana anabel anastasia anders anderson andre andrea andreas andrei
andres andrew andy anette angela angelica angelina angelo angie angus anika anil anisha anita anja ann anna annabel
annabelle anne annette annie anoop ansel anthony antoine anton antonia antonio anya april archer archie ari aria
ariana ariel arjun arlene arlo armando arnav arnold aron arthur arturo arun arya asha ashley ashton asif aspen astrid
athena atticus aubrey audrey august augusta augustin augustine aurelia aurora austin autumn ava avery avi avery axel
ayaan ayesha ayla aylin bailey barbara barney barry bart bartholomew basil beatrice beatrix beau becky belinda bella
ben benedict benjamin bennett benny bernadette bernard bernardo bernice bert bertha beth bethany betsy betty beverly
bianca bill billie billy birgit bjorn blair blake blanca blanche bo bob bobbi bobby bonnie boris brad bradford bradley
brady brandi brandon brandy brenda brendan brendon brent brett brian briana brianna bridget brigitte britney brittany
brock brodie brody brooke brooklyn bruce bruno bryan bryant bryce bryony bryson buddy byron caden caitlin caleb callie
callum calvin cameron camila camilla camille candace candice cara carina carl carla carles carlos carlton carly
carmen carol carole caroline carolyn carrie carson carter casey caspar cassandra cassidy cassie catalina catherine
cathy cecil cecilia cecily cedric celeste celia celine chad chandler chanel charity charlene charles charlie charlotte
chase chelsea cheryl chester chet cheyenne chiara chloe chris chrissy christa christian christina christine christoph
christophe christopher christy chuck ciara cindy claire clara clare clarence clarissa clark claude claudette claudia
claudio clay clayton clement clementine cleo clifford clint clinton clyde cody colby cole coleen colette colin colleen
collin colton conan connie connor conor conrad constance cora corbin cordelia corey corinne cornelius cory courtney
craig cristian cristina cruz crystal curtis cynthia cyril cyrus daisuke daisy dakota dale dallas dalton damian damon
dan dana dane daniel daniela daniele danielle danny dante daphne darcy daria darian dario darius darla darlene darnell
darrell darren darryl daryl dave david davide davis dawn dean deanna debbie deborah debra declan dee deepak deirdre
delia della delores denis denise dennis denny derek derrick desmond destiny devin devon dexter diana diane dianne
diego dimitri dina dinah dirk divya dmitri dolores dominic dominik dominique don donald donna donovan dora doreen
doris dorothy doug douglas drake drew duane duncan dustin dwayne dwight dylan earl ebony ed eddie edgar edith edmund
edna eduardo edward edwin eileen elaine elena eleanor eli elias elijah elisa elisabeth elise eliza elizabeth ella
ellen ellie elliot elliott ellis elmer eloise elsa elsie elton elvira elvis emanuel emeka emil emile emilia emiliano
emilie emilio emily emma emmanuel emmett emre enrique enzo eric erica erik erika erin ernest ernesto ervin esme
esmeralda esperanza estella estelle esther ethan ethel etienne eugene eugenia eva evan evangeline eve evelyn everett
ezekiel ezra fabian fabio faisal farah farid fatima federico felicia felicity felipe felix fernanda fernando fiona
fletcher flora florence floyd flynn forrest frances francesca francesco francis francisco franco frank frankie franz
fred freda freddie freddy frederick fredrik freya frida gabriel gabriela gabriella gabrielle gail gareth garrett gary
gavin gemma gene geneva genevieve geoffrey george georgia georgina gerald geraldine gerard gerardo gertrude gianna
gideon gilbert gillian gina giorgio giovanni giselle giulia giuseppe gladys glen glenda glenn gloria gordon grace
gracie graham grant greg gregg gregory greta gretchen griffin guadalupe guillermo gunnar gustavo guy gwen gwendolyn
hailey haley hamish hamza hank hannah hans harald harley harold harper harriet harrison harry harvey hassan hazel
heath heather hector heidi helen helena helga henri henrietta henrik henry herbert herman hilary hilda hiroshi holly
homer hope horace howard hubert hudson hugh hugo humberto hunter ian ibrahim ida ignacio igor ike ilse imani imogen
imran ines inez inga ingrid ira irene iris irma isaac isabel isabella isabelle isaiah isla ismael israel ivan ivy
jace jack jackie jackson jacob jacqueline jacques jade jaden jai jaime jake jakob jamal james jameson jamie jan jana
jane janelle janet janice janine jared jarrod jasmine jason jasper javier jay jayden jayne jean jeanette jeanne jed
jeff jefferson jeffrey jen jenna jennifer jenny jeremiah jeremy jerome jerry jesse jessica jessie jesus jill jim
jimmy jo joan joann joanna joanne joao jocelyn jodi jody joe joel joey johan johanna johannes johnathan johnny
jon jonah jonas jonathan jordan jorge jose josef joseph josephine josh joshua josiah joy joyce juan juanita jude judith
judy jules julia julian juliana julie julien juliet julio julius june junior justin justine kai kaitlyn kamal kara
karan karen kari karim karin karina karl karla kate katelyn katherine kathleen kathryn kathy katie katrina kay kayla
kaylee keanu keith kelley kelly kelsey ken kendall kendra kenji kenneth kenny kent kerry kevin khalid kian kiara kieran
kim kimberly kirk kirsten kit klaus kris krishna kristen kristian kristin kristina kristy kurt kyle kylie lachlan
lacey lana lance lara larry lars laura lauren laurence laurie lawrence layla lea leah leandro lee leila leland lena
lenny leo leon leona leonard leonardo leonie leroy les leslie lester levi lewis lexi liam lila lillian lily lina
lincoln linda lindsay lindsey linus lionel lisa liz liza lloyd logan lois lola lorena lorenzo loretta lori lorraine
louie louis louisa louise lucas lucia luciana lucille lucy luigi luis luka lukas luke luna luther lydia lyle lynn
mabel mackenzie madeleine madeline madison mae maeve magdalena maggie magnus maisie malcolm malik mandy manuel mara
marc marcel marcela marcia marco marcos marcus margaret margarita margo margot maria mariah marian mariana marianne
marie marilyn marina mario marion marisa marissa marjorie mark marla marlene marley marshall marta martha martin
martina marty marvin mary mason mateo mathias matilda matt matteo matthew matthias maureen maurice mavis max maxim
maximilian maxine maxwell may maya megan meghan mehmet mei melanie melinda melissa melody melvin mercedes meredith
mia micah michael michaela michel michele michelle miguel mikael mike mikhail mila milan miles millie milo mindy
miranda miriam misty mitchell mohamed mohammad mohammed moira molly mona monica monique morgan moses muhammad muriel
murray myles myra myron nadia nadine nancy naomi naresh natalia natalie natasha nate nathan nathaniel neal ned neha
neil nell nellie nelson nestor niall nicholas nick nicky nicola nicolas nicole nigel nikhil niko nikola nikolai
nikolas nina noah noel noelle nora norah norma norman nova oliver olivia ollie omar oona orlando orson oscar oskar
otis otto owen pablo paige pamela paolo paris parker pascal pat patrice patricia patrick patsy patty paul paula
pauline pearl pedro peggy penelope penny percy perry pete peter petra phil philip philippa phillip phoebe phyllis
pierce pierre piper polly poppy pradeep pranav preston priya priyanka quentin quincy quinn rachel rafael raffaele
rahul raj rajesh ralph ramon ramona randall randy raphael raquel raul ravi ray raymond rebecca reggie regina reginald
reid rene renee reuben rex rhea rhonda ricardo richard rick ricky riley rita rob robbie robert roberta roberto robin
rocco rodney rodrigo roger rohan roland rolf roman romeo ron ronald ronan ronnie rory rosa rosalie rosalind rosemary
rosie ross rowan roxanne roy ruben rudolph rudy rufus rupert russell rusty ruth ryan sabrina sachin sadie sahil sally
salma salvador sam samantha samir sammy samuel sandeep sandra sandy sanjay santiago sara sarah sasha saul savannah
scarlett scott sean sebastian selena selma seth shane shannon sharon shaun shawn sheila shelby shelley sheri sherry
shirley shreya sid sidney sienna sierra silas simon simone siobhan sofia sonia sonja sophia sophie spencer stacey
stacy stan stanley stefan stefanie stella stephan stephanie stephen sterling steve steven stewart stuart sue sunil
susan susanna susie suzanne sven sybil sylvia sylvie tabitha tamara tammy tanya tara tatiana taylor ted teddy teresa
terrence terri terry tess tessa thea thelma theo theodore theresa thomas tia tiffany tim timothy tina tobias toby todd
tom tomas tommy toni tony tonya tori tracey traci tracy travis trent trevor trina tristan troy trudy tucker tyler
tyrone ulrich ulysses uma ursula valentina valentine valerie vanessa varun vaughn velma vera vernon veronica vicki
vickie victor victoria vijay vikram vince vincent viola violet virginia vivian viviana vivek wade walker wallace
walter wanda warren wayne wendell wendy wes wesley whitney wilbur wilfred will willa william willie willow wilma
wilson winifred winston wolfgang wyatt xander xavier ximena yan yara yasmin yolanda yosef yuki yusuf yvette yvonne
zach zachary zack zain zara zaria zeke zelda zoe zoey zuri
akiko amani anjali arnav bilal chidi chinwe dalia deepa dev farhan fumiko goran haruto hiro ifeoma ilya ishaan jamila
jiro kavya keiko kofi kwame lakshmi laszlo leilani lorna malia matias meera mihai milos nia nkechi nnamdi obinna oleg
olga pavel pooja radu rania rashid reza sakura sanjana sergei shanice shira sipho sunita takeshi tariq tatsuya thabo
tomasz uchenna vlad wei xin yaw yusuf zainab zoltan
aditya agustin aidan alejo alisa alvar amalia anais andrei aniyah arturo aurelio bastian beatriz benicio bettina
brigid caius camden carmela carys cian ciaran colm cormac dagny dario deshawn desiree eamon eilidh elif elin emeric
eoin erasmus esra fergus finn finley fionn freddy gaspard geraint gerda gwyneth hallie halvard hedda ingeborg isolde
iver jolene kasper keira kenzie kieran lise lorcan maddox magnus malachi marit mathilde mikko mirela niamh odette
odin oisin orla pia quinton rhys roisin saoirse seamus sian signe sindre solveig sorcha tadhg tamsin tiernan torben
ulla wren
"""

GIVEN_NAMES = frozenset(_GIVEN.split())

# Common English words, and the words a name can also be; a known name's part or a heuristic hit is never one of them.
_STOP = """
a about above across act action add after again against age ago agree air all allow almost alone along already also
although always am among an and angel another answer any anyone anything apple april are area arm army around arrive
art as ask at august autumn away baby back bad bag ball bank bar base basic be bear beat beautiful because become bed
been before begin behind being believe bell below best better between big bill bird bishop bit black blue board boat
body bone book both bottom box boy branch bread break bright bring brook brown buck build burn bush business but buy
by call came can cannot car card care carry case cash cast cat catch cause center certain chain chair chance change
chapter charge chase check child children choose church city claim class clay clean clear cliff close cloud coat
cold color come common cook cool cooper copy corn cost could count country course court cover cross crown crystal cry
cut dale dark date dawn day dead deal dean dear decide deep did die different dish do doctor does dog dollar don done
door down draw dream dress drew drink drive drop dry duke during each early earl earth east easy eat edge egg eight
either else end enough enter even ever every example eye face fact fair faith fall family far farm fast father fear
feel few field fight figure fill final find fine fire first fish fisher five flat floor flow flower fly follow food
foot for force ford forest form forward found four frank free fresh friend from front fruit full game garden gate
gave general gentle get gift girl give glad glass glen go gold golden good got grace grand grass gray great green
ground group grow guard guess guide guy had hair half hall hand happen happy hard has hat have he head hear heart heat
heavy held help her here high hill him his hit hold hole holly home hope horse hot hour house how however hunt
hunter ice idea if in inch include indeed instead interest into iron is island it its jack jay job join joy judge
july jump june just keep kept key kid kind king knew know lady lake land lane language large last late laugh law lay
lead learn least leave left less let letter level lie life light like line list listen little live long look lose
lot love low lucky made main major make man many march mark market mason master matter may me mean measure meet
member men middle might mile miles milk mind mine minute miss modern moment money month moon more morning most mother
move much music must my name nation near need never new next nice night nine no noble none north nose not note
nothing notice now number object of off offer often oh oil old on once one only open or order other our out over
own page paint pair paper park parker part party pass past pat path pay peace pearl penny people perhaps person
pick piece pine place plain plan plant play please point poor pope position possible pound power present press
pretty price prince print probable problem process produce product program prove pull put queen question quick
quiet rain raise ran range rather reach read ready real reason red reed remember rest rich ride right ring river road
rock rose round row rule run rusty said sage sail same sandy save saw say school sea season second see seed seem
sell send sense sent serve set seven several shall shape she ship shore short should show side sign silver simple
since sing sit six size sky small smith snow so soft some son song soon sound south space speak special spell spring
square stand star start state stay steel step sterling still stone stood stop store storm story straight strange
street strong study such sudden sugar summer sun sure surface swift table tail take talk tall taylor teach tell ten
term test than that the their them then there these they thing think this those though thought three through tie
time to today together told tone too took top total touch toward town track trade train tree trip true try turn two
under unit until up upon us use usual valley very view voice wade wait walk walker wall want war warm was wash watch
water wave way we wear weather week well went were west what wheel when where which while white who whole why wide
wild will win wind window winter wish with within without wonder wood word work world would write wrong yard year
yes yet you young your
abbey admiral angel art baker banks barber bell berry bishop black bond booker bowman brand brew brooks butler
carver chance chapman cherry christmas clay coleman cook cotton crane curry dash day denver dodge drake dusty easter
eden elm english faith falcon fox frost gardner gay goodman grant gray green guy hall harbor hardy hawk heath holiday
honey hope house hunt ivy jewel jolly justice king knight lake lamb lark lord love lucky marsh may meadow mercy
miller moody moon moss nash newman noble oak page palmer parsons patience pepper pierce piper poe pope porter post
prince rain rainbow raven ray rich rider rivers robin rocky rook ruby rush sable sage salem savage scout shepherd
silver sky sparrow spring steel stone storm strong summer sunny swan sweet temple trinity true tucker victory vine
ward warren waters webb west wolf woods wren young
admin agent alpha amber auto banner basic beacon bolt boss brave candy chip coral cube delta dot echo element ember
fable field flash frame gale gem haven jade jet kit lark legacy liberty link logic lumen magic marshal max mesh mint
nova onyx opal orbit pilot pixel prime pulse quest radar rebel relay ridge rocket rune scout shadow sonic spark
spirit stellar sterling stream sunny tango titan token trace trigger union vector venture vista zen sonnet opus haiku
claude mercury atlas apollo iris orion phoenix ash rails ruby crystal elixir django flask spring rust
"""

STOPWORDS = frozenset(_STOP.split())

HONORIFICS = ("Mr", "Mrs", "Ms", "Miss", "Mx", "Dr", "Prof", "Professor", "Sir", "Dame", "Madam", "Mme", "Herr", "Frau")
GREETINGS = ("Hi", "Hello", "Hey", "Dear", "Thanks", "Thank you", "Cheers", "Morning", "Good morning", "Afternoon",
             "cc", "CC", "Cc", "Regards", "Best", "Love", "Welcome", "Congrats", "Sorry", "Ping", "ping")

# Capitalised words that, after a given name, do not make it a person ("Jason Encoder", "Phoenix LiveView").
NOT_SURNAME = frozenset("""
api app apps auth bar beta bot box build card cli client code config controller core crm data db demo dev doc docs
done edit editor encoder engine error event file files form framework gem guide helper hook id index item json kit
lib library list live liveview loader log login logout main manager map mix mode model module new node page panel
plan plugin pr proxy query queue repo request router run runner schema script sdk server service session setup sheet
site spec specs step store suite task team template test tests text theme todo tool tools type ui update user users
view web wiki worker workflow yaml
""".split())
